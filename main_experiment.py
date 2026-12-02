
"""
AIS Spare Bit Authentication Scheme — Main Experiment
Ed25519 truncated signature via spare bit accumulation

Kontribusi:
- Zero slot overhead: signature disisipkan ke 2 spare bit native AIS type 1/2/3
- Backward compatible: receiver lama baca spare bit sebagai 00, tidak ada efek
- Yang di-sign: MMSI + epoch_id (autentikasi identitas vessel, bukan posisi)

Cara pakai:
    pip install cryptography pandas numpy tabulate
    python main_experiment.py <folder_data_ais>

Output: folder results/ berisi CSV dan print tabel ke terminal
"""

import sys
import pandas as pd
import numpy as np
import time
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature

# ── CONFIG ────────────────────────────────────────────────────────────────────
# folder data AIS bisa dikasih lewat argumen, default ./data
DATA_PATH   = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data")
RESULTS_DIR = Path("results")
N_VESSELS   = 50        # jumlah MMSI unik yang disampling
N_SAMPLES   = 200       # berapa kali sign/verify diulang per experiment
CHUNK_SIZE  = 100_000   # baca CSV per chunk (hemat RAM untuk file 700MB)

# ── Konstanta AIS (ITU-R M.1371) ──────────────────────────────────────────────
AIS_SPARE_BITS    = 2       # bit spare per message type 1/2/3 (bit 143-144)
AIS_MSG_BITS      = 168     # total bit per AIS message
AIS_SLOT_DURATION = 26.67   # ms per TDMA slot
EPOCH_SEC         = 600     # 10 menit = 1 epoch akumulasi

VESSEL_CLASSES = {
    'Class A >23kn':  2,
    'Class A normal': 10,
    'Class A lambat': 30,
    'Class B':        180,
}

TRUNC_SIZES = [64, 32, 16, 8]  # byte — 64=penuh, lainnya truncated

# Kolom yang mungkin ada di berbagai format AIS CSV (auto-detect)
CANDIDATE_COLS = {
    'mmsi':      ['mmsi', 'MMSI', 'vessel_id', 'shipid'],
    'lat':       ['lat', 'latitude', 'LAT', 'LATITUDE'],
    'lon':       ['lon', 'lng', 'longitude', 'LON', 'LONGITUDE'],
    'sog':       ['sog', 'SOG', 'speed', 'speed_over_ground'],
    'cog':       ['cog', 'COG', 'course', 'course_over_ground'],
    'timestamp': ['timestamp', 'basedatetime', 'base_date_time',
                  'datetime', 'time', 'dt', 'BaseDateTime'],
}


# ══════════════════════════════════════════════════════════════════════════════
# BAGIAN 1 — Load & prep data
# ══════════════════════════════════════════════════════════════════════════════

def detect_columns(df: pd.DataFrame) -> dict:
    """Auto-detect nama kolom yang relevan dari DataFrame."""
    mapping = {}
    cols_lower = {c.lower(): c for c in df.columns}
    for field, candidates in CANDIDATE_COLS.items():
        for cand in candidates:
            if cand.lower() in cols_lower:
                mapping[field] = cols_lower[cand.lower()]
                break
    return mapping


def load_ais_data(path: Path, n_vessels: int = 50):
    """
    Load CSV besar secara chunked, ambil N_VESSELS MMSI unik.
    Return (df_sample, col_mapping).
    """
    print(f"\nLoading data dari: {path}")

    # Cari file CSV
    if path.is_dir():
        csv_files = sorted(path.glob("*.csv"))
        if not csv_files:
            csv_files = sorted(path.glob("**/*.csv"))
        if not csv_files:
            raise FileNotFoundError(f"Tidak ada file CSV di {path}")
        csv_file = csv_files[0]
        print(f"  File: {csv_file.name} ({csv_file.stat().st_size / 1e6:.1f} MB)")
    elif path.suffix.lower() == '.csv':
        csv_file = path
    else:
        raise FileNotFoundError(f"Path tidak valid: {path}")

    # Baca header
    header_df = pd.read_csv(csv_file, nrows=5)
    col_map   = detect_columns(header_df)
    print(f"  Kolom terdeteksi : {col_map}")
    print(f"  Semua kolom      : {list(header_df.columns)}")

    if 'mmsi' not in col_map:
        raise ValueError(
            f"Kolom MMSI tidak ditemukan. Kolom tersedia: {list(header_df.columns)}\n"
            f"Tambahkan nama kolom MMSI ke CANDIDATE_COLS['mmsi'] di bagian CONFIG."
        )

    mmsi_col = col_map['mmsi']

    # Kumpulkan MMSI unik dari chunk awal
    print(f"  Sampling {n_vessels} MMSI unik...")
    mmsi_set = set()
    for chunk in pd.read_csv(csv_file, chunksize=CHUNK_SIZE, low_memory=False):
        mmsi_set.update(chunk[mmsi_col].dropna().astype(int).unique())
        if len(mmsi_set) >= n_vessels * 3:
            break

    sampled_mmsi = list(mmsi_set)[:n_vessels]

    # Baca baris untuk MMSI terpilih
    print(f"  Membaca baris untuk {n_vessels} vessel...")
    rows = []
    total = 0
    for chunk in pd.read_csv(csv_file, chunksize=CHUNK_SIZE, low_memory=False):
        subset = chunk[chunk[mmsi_col].isin(sampled_mmsi)]
        rows.append(subset)
        total += len(subset)
        if total >= n_vessels * 500:
            break

    df = pd.concat(rows, ignore_index=True)
    print(f"  Total baris loaded: {len(df):,}")
    print(f"  Preview:")
    print(df.head(3).to_string())
    return df, col_map


def encode_ais_payload(row: pd.Series, col_map: dict) -> bytes:
    """Encode satu baris AIS jadi bytes."""
    parts = []
    for field in ['mmsi', 'lat', 'lon', 'sog', 'cog', 'timestamp']:
        if field in col_map:
            parts.append(str(row[col_map[field]]))
    return ','.join(parts).encode()


def make_epoch_payload(mmsi: int, epoch_id: int) -> bytes:
    """Payload yang di-sign: MMSI + epoch_id."""
    return f"MMSI:{mmsi}|EPOCH:{epoch_id}".encode()


# ══════════════════════════════════════════════════════════════════════════════
# BAGIAN 2 — Kriptografi Ed25519
# ══════════════════════════════════════════════════════════════════════════════

def generate_keypair():
    priv = Ed25519PrivateKey.generate()
    return priv, priv.public_key()


def sign_ed25519(priv, payload: bytes) -> bytes:
    return priv.sign(payload)


def verify_ed25519(pub, payload: bytes, sig: bytes) -> bool:
    try:
        pub.verify(sig, payload)
        return True
    except InvalidSignature:
        return False


def truncate_sig(sig: bytes, n_bytes: int) -> bytes:
    return sig[:n_bytes]


# ══════════════════════════════════════════════════════════════════════════════
# BAGIAN 3 — Spare bit scheme
# ══════════════════════════════════════════════════════════════════════════════

def fragment(sig: bytes, bits_per_msg: int = 2) -> list:
    """Pecah signature jadi list chunk integer, masing-masing bits_per_msg bit."""
    bits = ''.join(f'{b:08b}' for b in sig)
    chunks = []
    for i in range(0, len(bits), bits_per_msg):
        chunk = bits[i:i + bits_per_msg].ljust(bits_per_msg, '0')
        chunks.append(int(chunk, 2))
    return chunks


def reassemble(chunks: list, bits_per_msg: int, total_bytes: int) -> bytes:
    """Rekonstruksi bytes dari list chunk."""
    bits = ''.join(f'{c:0{bits_per_msg}b}' for c in chunks)
    bits = bits[:total_bytes * 8]
    result = bytearray()
    for i in range(0, len(bits), 8):
        byte_str = bits[i:i + 8]
        if len(byte_str) == 8:
            result.append(int(byte_str, 2))
    return bytes(result)


def simulate_loss(chunks: list, loss_rate: float, seed: int = 42) -> list:
    """Simulasi packet loss — chunk hilang diganti None."""
    rng = np.random.default_rng(seed)
    return [None if rng.random() < loss_rate else c for c in chunks]


# ══════════════════════════════════════════════════════════════════════════════
# EXPERIMENT 1 — Sign/verify performance dari data AIS nyata
# ══════════════════════════════════════════════════════════════════════════════

def exp1_performance(df: pd.DataFrame, col_map: dict) -> pd.DataFrame:
    print("\n" + "=" * 60)
    print("EXPERIMENT 1: Ed25519 Sign/Verify Performance (real AIS data)")
    print("=" * 60)

    priv, pub = generate_keypair()
    sample    = df.sample(min(N_SAMPLES, len(df)), random_state=42)

    sign_times, verify_times, sig_sizes = [], [], []

    for _, row in sample.iterrows():
        payload = encode_ais_payload(row, col_map)

        t0  = time.perf_counter()
        sig = sign_ed25519(priv, payload)
        t1  = time.perf_counter()
        sign_times.append((t1 - t0) * 1000)
        sig_sizes.append(len(sig))

        t2 = time.perf_counter()
        verify_ed25519(pub, payload, sig)
        t3 = time.perf_counter()
        verify_times.append((t3 - t2) * 1000)

    results = pd.DataFrame([{
        'Algorithm':        'Ed25519',
        'Sig_bytes':        int(np.median(sig_sizes)),
        'Sig_bits':         int(np.median(sig_sizes)) * 8,
        'Sign_ms_median':   round(np.median(sign_times), 4),
        'Sign_ms_mean':     round(np.mean(sign_times), 4),
        'Sign_ms_std':      round(np.std(sign_times), 4),
        'Verify_ms_median': round(np.median(verify_times), 4),
        'Verify_ms_mean':   round(np.mean(verify_times), 4),
        'Verify_ms_std':    round(np.std(verify_times), 4),
        'N_samples':        len(sample),
    }])

    print(results.to_markdown(index=False))
    return results


# ══════════════════════════════════════════════════════════════════════════════
# EXPERIMENT 2 — Accumulation window per vessel class & truncation size
# ══════════════════════════════════════════════════════════════════════════════

def exp2_accumulation_window() -> pd.DataFrame:
    print("\n" + "=" * 60)
    print("EXPERIMENT 2: Accumulation Window per Vessel Class")
    print("=" * 60)

    rows = []
    for vessel, interval in VESSEL_CLASSES.items():
        for trunc_bytes in TRUNC_SIZES:
            trunc_bits     = trunc_bytes * 8
            msgs_needed    = int(np.ceil(trunc_bits / AIS_SPARE_BITS))
            time_sec       = msgs_needed * interval
            time_min       = time_sec / 60
            msgs_per_epoch = EPOCH_SEC // interval
            security_bits  = trunc_bits // 2

            if time_min <= 2:
                feasibility = 'Real-time ✓'
            elif time_min <= 10:
                feasibility = 'Feasible ✓'
            elif time_min <= 30:
                feasibility = 'Audit only ⚠'
            else:
                feasibility = 'Not feasible ✗'

            rows.append({
                'Vessel_Class':   vessel,
                'Interval_sec':   interval,
                'Sig_bytes':      trunc_bytes,
                'Sig_bits':       trunc_bits,
                'Msgs_needed':    msgs_needed,
                'Time_sec':       time_sec,
                'Time_min':       round(time_min, 1),
                'Msgs_per_epoch': msgs_per_epoch,
                'Security_bits':  security_bits,
                'Feasibility':    feasibility,
            })

    df = pd.DataFrame(rows)
    print(df.to_markdown(index=False))
    return df


# ══════════════════════════════════════════════════════════════════════════════
# EXPERIMENT 3 — End-to-end spare bit simulation per MMSI dari data nyata
# ══════════════════════════════════════════════════════════════════════════════

def exp3_spare_bit_simulation(
    df: pd.DataFrame,
    col_map: dict,
    trunc_bytes: int = 16,
    loss_rates: list = [0.0, 0.05, 0.10, 0.20],
) -> pd.DataFrame:
    print("\n" + "=" * 60)
    print(f"EXPERIMENT 3: End-to-End Spare Bit Simulation")
    print(f"  Truncation: {trunc_bytes} byte | Loss rates: {loss_rates}")
    print("=" * 60)

    if 'mmsi' not in col_map:
        print("  Kolom MMSI tidak ditemukan, skip.")
        return pd.DataFrame()

    mmsi_col  = col_map['mmsi']
    mmsi_list = df[mmsi_col].dropna().astype(int).unique()[:10]
    priv, pub = generate_keypair()

    rows = []
    for mmsi in mmsi_list:
        payload   = make_epoch_payload(int(mmsi), epoch_id=1)
        sig_full  = sign_ed25519(priv, payload)
        sig_trunc = truncate_sig(sig_full, trunc_bytes)
        chunks    = fragment(sig_trunc, AIS_SPARE_BITS)

        for loss_rate in loss_rates:
            received = simulate_loss(chunks, loss_rate)
            n_lost   = sum(1 for c in received if c is None)
            has_gap  = any(c is None for c in received)

            if has_gap:
                status = 'FAIL (gap)'
            else:
                recovered = reassemble(received, AIS_SPARE_BITS, trunc_bytes)
                status    = 'OK ✓' if recovered == sig_trunc else 'FAIL (corrupt)'

            rows.append({
                'MMSI':        mmsi,
                'Sig_bytes':   trunc_bytes,
                'Loss_rate':   f'{int(loss_rate * 100)}%',
                'Chunks_sent': len(chunks),
                'Chunks_lost': n_lost,
                'Status':      status,
            })

    df_result = pd.DataFrame(rows)
    print(df_result.to_markdown(index=False))

    print("\nRingkasan success rate:")
    summary = (
        df_result.groupby('Loss_rate')['Status']
        .apply(lambda x: round((x == 'OK ✓').mean() * 100, 1))
        .reset_index()
    )
    summary.columns = ['Loss_rate', 'Success_%']
    print(summary.to_markdown(index=False))

    return df_result


# ══════════════════════════════════════════════════════════════════════════════
# EXPERIMENT 4 — Update rate aktual dari data nyata per MMSI
# ══════════════════════════════════════════════════════════════════════════════

def exp4_real_update_rate(df: pd.DataFrame, col_map: dict) -> pd.DataFrame:
    """
    Hitung update interval aktual per MMSI dari data nyata.
    Validasi asumsi vessel class di experiment 2.
    """
    print("\n" + "=" * 60)
    print("EXPERIMENT 4: Real Update Rate per MMSI dari Data AIS")
    print("=" * 60)

    if 'mmsi' not in col_map or 'timestamp' not in col_map:
        print("  Kolom MMSI atau timestamp tidak ditemukan, skip.")
        return pd.DataFrame()

    mmsi_col = col_map['mmsi']
    ts_col   = col_map['timestamp']

    try:
        df = df.copy()
        df['_ts'] = pd.to_datetime(df[ts_col], infer_datetime_format=True, errors='coerce')
    except Exception as e:
        print(f"  Gagal parse timestamp: {e}, skip.")
        return pd.DataFrame()

    df_valid  = df.dropna(subset=[mmsi_col, '_ts'])
    mmsi_list = df_valid[mmsi_col].astype(int).value_counts().head(20).index

    rows = []
    for mmsi in mmsi_list:
        vessel_df = df_valid[df_valid[mmsi_col].astype(int) == mmsi].sort_values('_ts')
        if len(vessel_df) < 5:
            continue

        intervals = vessel_df['_ts'].diff().dt.total_seconds().dropna()
        intervals = intervals[(intervals > 0) & (intervals < 3600)]

        if len(intervals) == 0:
            continue

        med_interval = intervals.median()

        if med_interval <= 3:
            v_class = 'Class A >23kn'
        elif med_interval <= 15:
            v_class = 'Class A normal'
        elif med_interval <= 60:
            v_class = 'Class A lambat'
        else:
            v_class = 'Class B'

        msgs_needed   = int(np.ceil(16 * 8 / AIS_SPARE_BITS))
        time_min_16b  = (msgs_needed * med_interval) / 60
        msgs_needed8  = int(np.ceil(8 * 8 / AIS_SPARE_BITS))
        time_min_8b   = (msgs_needed8 * med_interval) / 60

        rows.append({
            'MMSI':              mmsi,
            'N_messages':        len(vessel_df),
            'Interval_med_sec':  round(med_interval, 1),
            'Interval_min_sec':  round(intervals.min(), 1),
            'Interval_max_sec':  round(intervals.max(), 1),
            'Vessel_class':      v_class,
            'Time_16byte_min':   round(time_min_16b, 1),
            'Time_8byte_min':    round(time_min_8b, 1),
        })

    df_result = pd.DataFrame(rows)
    if df_result.empty:
        print("  Tidak ada data cukup.")
        return df_result

    print(df_result.to_markdown(index=False))

    print("\nDistribusi vessel class dari data nyata:")
    dist = df_result['Vessel_class'].value_counts().reset_index()
    dist.columns = ['Vessel_class', 'Count']
    dist['Pct_%'] = (dist['Count'] / dist['Count'].sum() * 100).round(1)
    print(dist.to_markdown(index=False))

    return df_result


# ══════════════════════════════════════════════════════════════════════════════
# EXPERIMENT 5 — Truncation trade-off
# ══════════════════════════════════════════════════════════════════════════════

def exp5_truncation_tradeoff() -> pd.DataFrame:
    print("\n" + "=" * 60)
    print("EXPERIMENT 5: Truncation Size vs Security vs Feasibility")
    print("  (reference vessel: Class A normal, interval 10s)")
    print("=" * 60)

    priv, pub = generate_keypair()
    interval  = 10

    rows = []
    for trunc_bytes in TRUNC_SIZES:
        sign_times, verify_times = [], []

        for i in range(N_SAMPLES):
            payload = make_epoch_payload(mmsi=123456789, epoch_id=i)
            t0 = time.perf_counter()
            sig = sign_ed25519(priv, payload)
            t1 = time.perf_counter()
            sign_times.append((t1 - t0) * 1000)

            t2 = time.perf_counter()
            verify_ed25519(pub, payload, sig)
            t3 = time.perf_counter()
            verify_times.append((t3 - t2) * 1000)

        trunc_bits    = trunc_bytes * 8
        msgs_needed   = int(np.ceil(trunc_bits / AIS_SPARE_BITS))
        time_min      = (msgs_needed * interval) / 60
        security_bits = trunc_bits // 2

        rows.append({
            'Sig_bytes':      trunc_bytes,
            'Sig_bits':       trunc_bits,
            'Security_level': f'~2^{security_bits}',
            'Msgs_needed':    msgs_needed,
            'Time_min':       round(time_min, 1),
            'Sign_ms':        round(np.median(sign_times), 4),
            'Verify_ms':      round(np.median(verify_times), 4),
            'Overhead_%':     round(AIS_SPARE_BITS / AIS_MSG_BITS * 100, 2),
        })

    df = pd.DataFrame(rows)
    print(df.to_markdown(index=False))
    return df


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    print("=" * 60)
    print("AIS Spare Bit Authentication — Main Experiment")
    print("Ed25519 truncated signature via 2-bit spare field")
    print("=" * 60)

    RESULTS_DIR.mkdir(exist_ok=True)

    # Load data
    try:
        df, col_map = load_ais_data(DATA_PATH, n_vessels=N_VESSELS)
    except FileNotFoundError as e:
        print(f"\nERROR: {e}")
        print("Jalankan: python main_experiment.py <folder_data_ais>")
        return

    # Jalankan semua experiment
    r1 = exp1_performance(df, col_map)
    r2 = exp2_accumulation_window()
    r3 = exp3_spare_bit_simulation(df, col_map, trunc_bytes=16,
                                   loss_rates=[0.0, 0.05, 0.10, 0.20])
    r4 = exp4_real_update_rate(df, col_map)
    r5 = exp5_truncation_tradeoff()

    # Simpan semua hasil
    r1.to_csv(RESULTS_DIR / 'exp1_performance.csv',         index=False)
    r2.to_csv(RESULTS_DIR / 'exp2_accumulation_window.csv', index=False)
    if not r3.empty:
        r3.to_csv(RESULTS_DIR / 'exp3_spare_bit_sim.csv',   index=False)
    if not r4.empty:
        r4.to_csv(RESULTS_DIR / 'exp4_real_update_rate.csv',index=False)
    r5.to_csv(RESULTS_DIR / 'exp5_truncation_tradeoff.csv', index=False)

    print(f"\n{'='*60}")
    print(f"Hasil disimpan ke: {RESULTS_DIR.resolve()}")
    print(f"{'='*60}")


if __name__ == '__main__':
    main()
