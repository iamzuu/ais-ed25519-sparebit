"""
Visualisasi Hasil Experiment AIS Spare Bit Authentication
Membaca 5 CSV dari folder results/ dan generate dashboard HTML

Cara pakai:
    python visualize_results.py

Output: results/dashboard.html — buka di browser
"""

import pandas as pd
import numpy as np
import json
from pathlib import Path

RESULTS_DIR = Path("results")
OUTPUT_HTML = RESULTS_DIR / "dashboard.html"

# ── Load semua CSV ─────────────────────────────────────────────────────────────

def load_results():
    files = {
        'exp1': 'exp1_performance.csv',
        'exp2': 'exp2_accumulation_window.csv',
        'exp3': 'exp3_spare_bit_sim.csv',
        'exp4': 'exp4_real_update_rate.csv',
        'exp5': 'exp5_truncation_tradeoff.csv',
    }
    data = {}
    for key, fname in files.items():
        path = RESULTS_DIR / fname
        if path.exists():
            data[key] = pd.read_csv(path)
            print(f"  Loaded: {fname} ({len(data[key])} rows)")
        else:
            print(f"  MISSING: {fname}")
            data[key] = pd.DataFrame()
    return data


def df_to_json(df):
    if df.empty:
        return '[]'
    return df.to_json(orient='records')


def feasibility_color(label):
    if 'Real-time' in str(label):
        return '#22c55e'
    elif 'Feasible' in str(label):
        return '#86efac'
    elif 'Audit' in str(label):
        return '#fbbf24'
    else:
        return '#f87171'


def build_html(data):
    e1 = data['exp1']
    e2 = data['exp2']
    e3 = data['exp3']
    e4 = data['exp4']
    e5 = data['exp5']

    # ── Prepare chart data ─────────────────────────────────────────────────────

    # Exp1: sign/verify bar
    e1_sign   = float(e1['Sign_ms_median'].iloc[0])   if not e1.empty else 0
    e1_verify = float(e1['Verify_ms_median'].iloc[0]) if not e1.empty else 0
    e1_size   = int(e1['Sig_bytes'].iloc[0])           if not e1.empty else 64
    e1_n      = int(e1['N_samples'].iloc[0])           if not e1.empty else 0

    # Exp2: heatmap data — pivot vessel x sig_bytes → time_min
    e2_json = df_to_json(e2)

    # Exp3: success rate per loss rate
    e3_summary = {}
    if not e3.empty:
        for lr, grp in e3.groupby('Loss_rate'):
            e3_summary[lr] = round((grp['Status'] == 'OK ✓').mean() * 100, 1)
    e3_json = json.dumps(e3_summary)

    # Exp4: vessel class distribution
    e4_dist = {}
    if not e4.empty:
        e4_dist = e4['Vessel_class'].value_counts().to_dict()
    e4_json = json.dumps(e4_dist)

    # Exp4: interval scatter data
    e4_scatter = df_to_json(e4[['MMSI', 'Interval_med_sec', 'N_messages', 'Vessel_class', 'Time_16byte_min']]) if not e4.empty else '[]'

    # Exp5: truncation tradeoff
    e5_json = df_to_json(e5)

    # ── Overall verdict ────────────────────────────────────────────────────────
    # Berhasil jika: sign <1ms, ada kombinasi feasible, 0% loss = OK
    verdict_ok = (
        e1_sign < 1.0 and
        (not e2.empty and (e2['Feasibility'].str.contains('✓')).any()) and
        (not e3.empty and (e3['Status'] == 'OK ✓').any())
    )
    verdict_text  = "SCHEME FEASIBLE" if verdict_ok else "NEEDS REVISION"
    verdict_color = "#22c55e" if verdict_ok else "#f87171"

    html = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AIS Spare Bit Auth — Results Dashboard</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
  @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&family=Syne:wght@400;700;800&display=swap');

  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

  :root {{
    --bg:      #0a0e1a;
    --surface: #111827;
    --card:    #1a2236;
    --border:  #1e3a5f;
    --text:    #e2e8f0;
    --muted:   #64748b;
    --accent:  #38bdf8;
    --green:   #22c55e;
    --yellow:  #fbbf24;
    --red:     #f87171;
    --mono:    'JetBrains Mono', monospace;
    --sans:    'Syne', sans-serif;
  }}

  body {{
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    min-height: 100vh;
    padding: 32px 24px;
  }}

  .header {{
    text-align: center;
    margin-bottom: 40px;
    padding-bottom: 32px;
    border-bottom: 1px solid var(--border);
  }}

  .header-tag {{
    font-family: var(--mono);
    font-size: 11px;
    letter-spacing: 0.15em;
    color: var(--accent);
    text-transform: uppercase;
    margin-bottom: 12px;
  }}

  .header h1 {{
    font-size: clamp(22px, 4vw, 36px);
    font-weight: 800;
    color: #fff;
    line-height: 1.2;
    margin-bottom: 8px;
  }}

  .header p {{
    font-size: 14px;
    color: var(--muted);
    font-family: var(--mono);
  }}

  .verdict-banner {{
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 16px;
    background: var(--card);
    border: 2px solid {verdict_color};
    border-radius: 12px;
    padding: 20px 32px;
    margin-bottom: 40px;
  }}

  .verdict-dot {{
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: {verdict_color};
    flex-shrink: 0;
    animation: pulse 2s infinite;
  }}

  @keyframes pulse {{
    0%, 100% {{ box-shadow: 0 0 0 0 {verdict_color}55; }}
    50%       {{ box-shadow: 0 0 0 8px {verdict_color}00; }}
  }}

  .verdict-text {{
    font-size: 20px;
    font-weight: 800;
    color: {verdict_color};
    letter-spacing: 0.05em;
  }}

  .verdict-sub {{
    font-family: var(--mono);
    font-size: 12px;
    color: var(--muted);
  }}

  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 20px;
    margin-bottom: 20px;
  }}

  .grid-wide {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
    margin-bottom: 20px;
  }}

  @media (max-width: 700px) {{
    .grid-wide {{ grid-template-columns: 1fr; }}
  }}

  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 24px;
  }}

  .card-title {{
    font-family: var(--mono);
    font-size: 11px;
    letter-spacing: 0.12em;
    color: var(--accent);
    text-transform: uppercase;
    margin-bottom: 4px;
  }}

  .card-heading {{
    font-size: 16px;
    font-weight: 700;
    color: #fff;
    margin-bottom: 20px;
  }}

  .stat-row {{
    display: flex;
    gap: 16px;
    margin-bottom: 20px;
    flex-wrap: wrap;
  }}

  .stat {{
    flex: 1;
    min-width: 100px;
    background: var(--surface);
    border-radius: 8px;
    padding: 14px 16px;
    border: 1px solid var(--border);
  }}

  .stat-val {{
    font-family: var(--mono);
    font-size: 24px;
    font-weight: 700;
    color: var(--accent);
    line-height: 1;
    margin-bottom: 4px;
  }}

  .stat-label {{
    font-size: 11px;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.08em;
  }}

  .stat-ok  {{ border-color: var(--green); }}
  .stat-ok .stat-val {{ color: var(--green); }}
  .stat-warn {{ border-color: var(--yellow); }}
  .stat-warn .stat-val {{ color: var(--yellow); }}
  .stat-bad  {{ border-color: var(--red); }}
  .stat-bad .stat-val {{ color: var(--red); }}

  canvas {{ max-width: 100%; }}

  .heatmap-wrap {{
    overflow-x: auto;
  }}

  table.heatmap {{
    border-collapse: collapse;
    width: 100%;
    font-family: var(--mono);
    font-size: 12px;
  }}

  table.heatmap th {{
    padding: 8px 12px;
    text-align: center;
    color: var(--muted);
    font-weight: 400;
    font-size: 11px;
    letter-spacing: 0.05em;
    border-bottom: 1px solid var(--border);
  }}

  table.heatmap td {{
    padding: 10px 12px;
    text-align: center;
    border-radius: 4px;
    font-weight: 700;
    font-size: 13px;
  }}

  .loss-bar-wrap {{
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}

  .loss-row {{
    display: flex;
    align-items: center;
    gap: 12px;
  }}

  .loss-label {{
    font-family: var(--mono);
    font-size: 13px;
    color: var(--muted);
    width: 40px;
    flex-shrink: 0;
  }}

  .loss-bar-bg {{
    flex: 1;
    height: 28px;
    background: var(--surface);
    border-radius: 6px;
    overflow: hidden;
    border: 1px solid var(--border);
  }}

  .loss-bar-fill {{
    height: 100%;
    display: flex;
    align-items: center;
    padding-left: 10px;
    font-family: var(--mono);
    font-size: 12px;
    font-weight: 700;
    color: #fff;
    border-radius: 6px;
    transition: width 1s ease;
  }}

  .loss-pct {{
    font-family: var(--mono);
    font-size: 13px;
    width: 50px;
    text-align: right;
    flex-shrink: 0;
  }}

  .scatter-dot {{
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    margin-right: 6px;
  }}

  .legend-row {{
    display: flex;
    gap: 16px;
    flex-wrap: wrap;
    margin-bottom: 12px;
  }}

  .legend-item {{
    display: flex;
    align-items: center;
    font-family: var(--mono);
    font-size: 11px;
    color: var(--muted);
  }}

  .note {{
    font-family: var(--mono);
    font-size: 11px;
    color: var(--muted);
    margin-top: 12px;
    padding: 10px 14px;
    background: var(--surface);
    border-radius: 6px;
    border-left: 3px solid var(--border);
    line-height: 1.7;
  }}

  .note.ok   {{ border-color: var(--green); }}
  .note.warn {{ border-color: var(--yellow); }}
  .note.bad  {{ border-color: var(--red); }}

  footer {{
    text-align: center;
    margin-top: 48px;
    padding-top: 24px;
    border-top: 1px solid var(--border);
    font-family: var(--mono);
    font-size: 11px;
    color: var(--muted);
  }}
</style>
</head>
<body>

<div class="header">
  <div class="header-tag">AIS Authentication Research · Experiment Dashboard</div>
  <h1>Spare Bit Accumulation Scheme<br>Ed25519 via Native AIS Spare Field</h1>
  <p>5 experiments · real AIS data · results/dashboard.html</p>
</div>

<div class="verdict-banner">
  <div class="verdict-dot"></div>
  <div>
    <div class="verdict-text">{verdict_text}</div>
    <div class="verdict-sub">Ed25519 spare bit accumulation · zero slot overhead · backward compatible</div>
  </div>
</div>

<!-- EXP 1 -->
<div class="grid" style="grid-template-columns: 1fr 2fr; margin-bottom:20px">
  <div class="card">
    <div class="card-title">Experiment 1</div>
    <div class="card-heading">Cryptographic Performance</div>
    <div class="stat-row" style="flex-direction:column">
      <div class="stat {'stat-ok' if e1_sign < 1 else 'stat-warn'}">
        <div class="stat-val">{e1_sign:.4f} ms</div>
        <div class="stat-label">Sign time (median)</div>
      </div>
      <div class="stat {'stat-ok' if e1_verify < 1 else 'stat-warn'}">
        <div class="stat-val">{e1_verify:.4f} ms</div>
        <div class="stat-label">Verify time (median)</div>
      </div>
      <div class="stat stat-ok">
        <div class="stat-val">{e1_size} B</div>
        <div class="stat-label">Signature size (fixed)</div>
      </div>
    </div>
    <div class="note ok">
      Sign {e1_sign:.3f}ms &lt;&lt; slot duration 26.67ms<br>
      → No computational bottleneck ✓<br>
      N = {e1_n} real AIS samples
    </div>
  </div>

  <div class="card">
    <div class="card-title">Experiment 1 — Sign vs Verify</div>
    <div class="card-heading">Time vs AIS Slot Duration</div>
    <canvas id="chart1" height="160"></canvas>
  </div>
</div>

<!-- EXP 2 -->
<div class="card" style="margin-bottom:20px">
  <div class="card-title">Experiment 2</div>
  <div class="card-heading">Accumulation Window — Feasibility Heatmap</div>
  <div class="heatmap-wrap">
    <table class="heatmap" id="heatmap2"></table>
  </div>
  <div class="note warn">
    Warna = waktu akumulasi dalam menit. Hijau = real-time/feasible. Kuning = audit only. Merah = tidak feasible.<br>
    Sweet spot: Class A bergerak cepat + sig ≤ 16 byte → ✓ Feasible
  </div>
</div>

<!-- EXP 3 + EXP 4 -->
<div class="grid-wide">
  <div class="card">
    <div class="card-title">Experiment 3</div>
    <div class="card-heading">Packet Loss vs Reconstruction Success</div>
    <div class="loss-bar-wrap" id="lossbar3"></div>
    <div class="note bad" id="note3"></div>
  </div>

  <div class="card">
    <div class="card-title">Experiment 4</div>
    <div class="card-heading">Real Update Rate per MMSI</div>
    <canvas id="chart4" height="200"></canvas>
    <div class="note ok" id="note4"></div>
  </div>
</div>

<!-- EXP 5 -->
<div class="card" style="margin-top:20px">
  <div class="card-title">Experiment 5</div>
  <div class="card-heading">Truncation Trade-off: Size · Security · Time</div>
  <canvas id="chart5" height="120"></canvas>
  <div class="note warn">
    Overhead kanal konstan 1.19% (2/168 bit) untuk semua ukuran — tidak berubah.<br>
    Pilih truncation berdasarkan kebutuhan: real-time → 8 byte (2^32 security), audit → 32 byte (2^128 security).
  </div>
</div>

<footer>
  AIS Spare Bit Authentication · Ed25519 · ITU-R M.1371 · ICMIC Paper · Generated by visualize_results.py
</footer>

<script>
const E2 = {e2_json};
const E3 = {e3_json};
const E4_dist = {e4_json};
const E4_scatter = {e4_scatter};
const E5 = {e5_json};

// ── Chart 1: Sign/Verify vs Slot Duration ─────────────────────────────────
new Chart(document.getElementById('chart1'), {{
  type: 'bar',
  data: {{
    labels: ['Sign (Ed25519)', 'Verify (Ed25519)', 'AIS Slot Duration'],
    datasets: [{{
      data: [{e1_sign}, {e1_verify}, 26.67],
      backgroundColor: [
        'rgba(56,189,248,0.7)',
        'rgba(34,197,94,0.7)',
        'rgba(248,113,113,0.3)',
      ],
      borderColor: ['#38bdf8','#22c55e','#f87171'],
      borderWidth: 1.5,
      borderRadius: 6,
    }}]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ display: false }} }},
    scales: {{
      y: {{
        title: {{ display: true, text: 'Milliseconds (ms)', color: '#64748b', font: {{ family: 'JetBrains Mono', size: 11 }} }},
        grid: {{ color: '#1e3a5f' }},
        ticks: {{ color: '#64748b', font: {{ family: 'JetBrains Mono', size: 11 }} }},
      }},
      x: {{ grid: {{ display: false }}, ticks: {{ color: '#94a3b8', font: {{ family: 'JetBrains Mono', size: 11 }} }} }}
    }}
  }}
}});

// ── Heatmap Exp 2 ─────────────────────────────────────────────────────────
(function() {{
  if (!E2.length) return;
  const vessels = [...new Set(E2.map(r => r.Vessel_Class))];
  const sizes   = [...new Set(E2.map(r => r.Sig_bytes))].sort((a,b)=>a-b);
  const table   = document.getElementById('heatmap2');

  // Header
  let thead = '<thead><tr><th>Vessel class</th>';
  sizes.forEach(s => {{ thead += `<th>${{s}} byte<br><span style="font-weight:400;font-size:10px">${{s*8}} bit</span></th>`; }});
  thead += '</tr></thead>';
  table.innerHTML = thead;

  // Body
  let tbody = '<tbody>';
  vessels.forEach(v => {{
    tbody += `<tr><td style="text-align:left;color:#94a3b8;padding:10px 12px">${{v}}</td>`;
    sizes.forEach(s => {{
      const row = E2.find(r => r.Vessel_Class === v && r.Sig_bytes === s);
      if (!row) {{ tbody += '<td>—</td>'; return; }}
      const t   = row.Time_min;
      const feas = row.Feasibility;
      let bg, fg;
      if (feas.includes('Real-time')) {{ bg='rgba(34,197,94,0.25)'; fg='#22c55e'; }}
      else if (feas.includes('Feasible')) {{ bg='rgba(134,239,172,0.15)'; fg='#86efac'; }}
      else if (feas.includes('Audit')) {{ bg='rgba(251,191,36,0.2)'; fg='#fbbf24'; }}
      else {{ bg='rgba(248,113,113,0.15)'; fg='#f87171'; }}
      tbody += `<td style="background:${{bg}};color:${{fg}}">${{t}}m</td>`;
    }});
    tbody += '</tr>';
  }});
  tbody += '</tbody>';
  table.innerHTML += tbody;
}})();

// ── Loss bars Exp 3 ───────────────────────────────────────────────────────
(function() {{
  const wrap = document.getElementById('lossbar3');
  const note = document.getElementById('note3');
  if (!Object.keys(E3).length) {{
    wrap.innerHTML = '<p style="color:#64748b;font-family:monospace">No data</p>';
    return;
  }}
  const entries = Object.entries(E3).sort((a,b) => parseFloat(a[0]) - parseFloat(b[0]));
  entries.forEach(([lr, pct]) => {{
    const color = pct === 100 ? '#22c55e' : pct > 50 ? '#fbbf24' : '#f87171';
    wrap.innerHTML += `
      <div class="loss-row">
        <div class="loss-label">${{lr}}</div>
        <div class="loss-bar-bg">
          <div class="loss-bar-fill" style="width:${{pct}}%;background:${{color}}40;border:1px solid ${{color}}">
            ${{pct > 15 ? pct + '%' : ''}}
          </div>
        </div>
        <div class="loss-pct" style="color:${{color}}">${{pct}}%</div>
      </div>`;
  }});

  const hasNoLoss = E3['0%'] === 100;
  note.textContent = hasNoLoss
    ? '0% loss → 100% reconstruction OK ✓ — tanpa FEC, loss sekecil apapun menyebabkan gagal. Ini motivasi FEC sebagai future work.'
    : 'Reconstruction gagal bahkan tanpa loss — periksa implementasi fragmentasi.';
  note.className = 'note ' + (hasNoLoss ? 'warn' : 'bad');
}})();

// ── Chart 4: Vessel class distribution ────────────────────────────────────
(function() {{
  const ctx  = document.getElementById('chart4');
  const note = document.getElementById('note4');
  if (!Object.keys(E4_dist).length) {{
    ctx.parentElement.innerHTML += '<p style="color:#64748b;font-family:monospace;font-size:12px">No timestamp data available</p>';
    return;
  }}
  const labels = Object.keys(E4_dist);
  const values = Object.values(E4_dist);
  const colors = ['#22c55e','#38bdf8','#fbbf24','#f87171'];

  new Chart(ctx, {{
    type: 'doughnut',
    data: {{
      labels,
      datasets: [{{ data: values, backgroundColor: colors.map(c => c+'99'), borderColor: colors, borderWidth: 1.5 }}]
    }},
    options: {{
      responsive: true,
      plugins: {{
        legend: {{
          position: 'right',
          labels: {{ color: '#94a3b8', font: {{ family: 'JetBrains Mono', size: 11 }}, padding: 14 }}
        }}
      }}
    }}
  }});

  const dominant = labels[values.indexOf(Math.max(...values))];
  note.textContent = `Distribusi vessel class dari data nyata. Mayoritas: ${{dominant}} — validasi asumsi experiment 2.`;
  note.className = 'note ok';
}})();

// ── Chart 5: Truncation trade-off ─────────────────────────────────────────
(function() {{
  if (!E5.length) return;
  const labels    = E5.map(r => r.Sig_bytes + ' byte');
  const timeData  = E5.map(r => r.Time_min);
  const signData  = E5.map(r => r.Sign_ms);
  const verifyData= E5.map(r => r.Verify_ms);

  new Chart(document.getElementById('chart5'), {{
    type: 'bar',
    data: {{
      labels,
      datasets: [
        {{
          label: 'Accumulation time (min)',
          data: timeData,
          backgroundColor: 'rgba(251,191,36,0.5)',
          borderColor: '#fbbf24',
          borderWidth: 1.5,
          borderRadius: 4,
          yAxisID: 'y',
        }},
        {{
          label: 'Sign time (ms)',
          data: signData,
          backgroundColor: 'rgba(56,189,248,0.6)',
          borderColor: '#38bdf8',
          borderWidth: 1.5,
          borderRadius: 4,
          yAxisID: 'y2',
          type: 'line',
          tension: 0.3,
          pointRadius: 5,
        }},
        {{
          label: 'Verify time (ms)',
          data: verifyData,
          backgroundColor: 'rgba(34,197,94,0.6)',
          borderColor: '#22c55e',
          borderWidth: 1.5,
          borderRadius: 4,
          yAxisID: 'y2',
          type: 'line',
          tension: 0.3,
          pointRadius: 5,
        }},
      ]
    }},
    options: {{
      responsive: true,
      interaction: {{ mode: 'index', intersect: false }},
      plugins: {{
        legend: {{
          labels: {{ color: '#94a3b8', font: {{ family: 'JetBrains Mono', size: 11 }}, padding: 16 }}
        }}
      }},
      scales: {{
        y: {{
          title: {{ display: true, text: 'Accum. time (min)', color: '#fbbf24', font: {{ family: 'JetBrains Mono', size: 11 }} }},
          ticks: {{ color: '#fbbf24', font: {{ family: 'JetBrains Mono', size: 11 }} }},
          grid: {{ color: '#1e3a5f' }},
        }},
        y2: {{
          position: 'right',
          title: {{ display: true, text: 'Crypto time (ms)', color: '#38bdf8', font: {{ family: 'JetBrains Mono', size: 11 }} }},
          ticks: {{ color: '#38bdf8', font: {{ family: 'JetBrains Mono', size: 11 }} }},
          grid: {{ display: false }},
        }},
        x: {{ ticks: {{ color: '#94a3b8', font: {{ family: 'JetBrains Mono', size: 11 }} }}, grid: {{ display: false }} }}
      }}
    }}
  }});
}})();
</script>
</body>
</html>"""
    return html


def main():
    print("=" * 60)
    print("AIS Spare Bit Auth — Visualisasi Dashboard")
    print("=" * 60)

    if not RESULTS_DIR.exists():
        print(f"\nERROR: Folder '{RESULTS_DIR}' tidak ditemukan.")
        print("Jalankan main_experiment.py dulu untuk generate hasil.")
        return

    print("\nLoading CSV results...")
    data = load_results()

    html = build_html(data)
    OUTPUT_HTML.write_text(html, encoding='utf-8')

    print(f"\nDashboard disimpan ke: {OUTPUT_HTML.resolve()}")
    print("Buka file tersebut di browser.")

    # Auto-open di browser kalau bisa
    try:
        import webbrowser
        webbrowser.open(OUTPUT_HTML.resolve().as_uri())
        print("Browser dibuka otomatis.")
    except Exception:
        pass


if __name__ == '__main__':
    main()
