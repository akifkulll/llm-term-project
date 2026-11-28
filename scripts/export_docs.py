"""Export the architecture diagram and the presentation for the PDFs (SWE015 §10.1 / §10.2).

    python scripts/export_docs.py                       # latest results/*.json
    python scripts/export_docs.py --run results/<run>.json --price-in 0.15 --price-out 0.60

Writes
    docs/assets/architecture.svg / .png   the mermaid diagram from docs/ARCHITECTURE.md (for the report PDF)
    docs/slides/slides.html               the 10 required slides, numbers read from the evaluation run
    docs/slides/TurkishQL_Sunum.pdf       the presentation PDF

Team names come from docs/team.csv (one row per member, same as the shared Excel). Every slide number is read from
the run file, so re-running the evaluation and then this script keeps the slides in sync with your own results.
Needs Microsoft Edge or Google Chrome (headless) and internet access once for mermaid from the jsDelivr CDN.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from turkishql.config import settings  # noqa: E402
from turkishql.evaluation.gain import compute, latest_run, load_manual  # noqa: E402

DOCS = ROOT / "docs"
ASSETS = DOCS / "assets"
SLIDES = DOCS / "slides"
MERMAID_CDN = "https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"

BROWSERS = [
    os.environ.get("BROWSER_PATH", ""),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome", "chromium", "chromium-browser", "microsoft-edge",
]

METHOD_LABELS = {
    "zero_shot": "Zero-shot",
    "few_shot": "Statik few-shot (eski sistem)",
    "translate_en": "İngilizceye çevir + few-shot",
    "turkishql": "TurkishQL",
    "turkishql_no_linking": "TurkishQL − linking (ablation)",
    "turkishql_no_correction": "TurkishQL − düzeltme (ablation)",
}


def find_browser() -> str:
    for b in BROWSERS:
        if b and (Path(b).exists() or shutil.which(b)):
            return shutil.which(b) or b
    raise SystemExit("Edge/Chrome not found. Set BROWSER_PATH to a Chromium-based browser.")


def run_browser(browser: str, *args: str) -> str:
    with tempfile.TemporaryDirectory() as prof:
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", *args]
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=120).stdout


# ------------------------------------------------------------------ diagram
def export_diagram(browser: str) -> Path:
    src = (DOCS / "ARCHITECTURE.md").read_text(encoding="utf-8")
    m = re.search(r"```mermaid\n(.*?)```", src, re.S)
    if not m:
        raise SystemExit("No mermaid block in docs/ARCHITECTURE.md")
    page = f"""<!doctype html><meta charset="utf-8"><body style="margin:0;background:#fff">
<pre class="mermaid">{html.escape(m.group(1))}</pre>
<script src="{MERMAID_CDN}"></script>
<script>mermaid.initialize({{startOnLoad:true, theme:'neutral', flowchart:{{htmlLabels:false, curve:'basis'}},
 themeVariables:{{fontFamily:'Arial, sans-serif', fontSize:'15px'}}}});</script></body>"""
    ASSETS.mkdir(parents=True, exist_ok=True)
    tmp = ASSETS / "_diagram.html"
    tmp.write_text(page, encoding="utf-8")
    dom = run_browser(browser, "--virtual-time-budget=15000", "--dump-dom", tmp.as_uri())
    svg = re.search(r"<svg[^>]*id=\"mermaid-\d+\".*?</svg>|<svg.*</svg>", dom, re.S)
    if not svg:
        tmp.unlink(missing_ok=True)
        raise SystemExit("Mermaid did not render (no internet for the CDN?).")
    text = svg.group(0)
    if "xmlns=" not in text[:300]:
        text = text.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    text = text.replace("<br>", "<br/>")
    out = ASSETS / "architecture.svg"
    out.write_text(text, encoding="utf-8")

    vb = re.search(r'viewBox="([\d.\-]+) ([\d.\-]+) ([\d.]+) ([\d.]+)"', text)
    w, h = (int(float(vb.group(3))) + 2, int(float(vb.group(4))) + 2) if vb else (1400, 1600)
    tmp.write_text(f'<!doctype html><body style="margin:0;background:#fff"><img src="architecture.svg" '
                   f'width="{w}" height="{h}" style="display:block"></body>', encoding="utf-8")
    png = ASSETS / "architecture.png"
    run_browser(browser, f"--window-size={w},{h}", "--force-device-scale-factor=2", "--hide-scrollbars",
                f"--screenshot={png}", tmp.as_uri())
    tmp.unlink(missing_ok=True)
    print(f"diagram: {out.relative_to(ROOT)}, {png.relative_to(ROOT)}")
    return out


# ------------------------------------------------------------------ slides
def load_team() -> list[dict]:
    p = DOCS / "team.csv"
    if not p.exists():
        return []
    with p.open(encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def e(x) -> str:  # noqa: ANN001
    return html.escape(str(x))


def table(head: list[str], rows: list[list], cls: str = "") -> str:
    h = "".join(f"<th>{e(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


def bar(value: float, best: bool = False) -> str:
    return (f'<div class="bar"><span style="width:{value:.1f}%" class="{"best" if best else ""}"></span>'
            f'<b>{value:.1f}</b></div>')


FLOW = """<div class="flow">
<div class="st user">Türkçe soru<small>Streamlit · app.py</small></div>
<div class="st">1 · Şema &amp; değer bağlama<small>eş anlamlılar · bulanık değer eşleme · iş sözlüğü · FK join yolu</small></div>
<div class="st">2 · Dinamik few-shot<small>24 örnekten en benzer 4'ü</small></div>
<div class="st">3 · Prompt<small>budanmış şema · değer ipuçları · tarih aralıkları</small></div>
<div class="st llm">4 · SQL üretimi — LLM<small>OpenAI-uyumlu HTTP → Ollama (yerel)</small></div>
<div class="st">5 · Statik doğrulama<small>sqlglot AST · tablo beyaz listesi · değer doğrulama</small></div>
<div class="st">6 · Salt-okunur çalıştırma<small>SQLite mode=ro · authorizer · 5 s · 1000 satır</small></div>
<div class="st user">Tablo · grafik · özet<small>charts.py · isteğe bağlı LLM özeti</small></div>
<div class="loop">7 · Otomatik düzeltme<small>hata / boş sonuç LLM'e geri verilir (en fazla 2)</small></div>
</div>"""


def build_slides(run: dict, gain: dict, team: list[dict], diagram: str = "") -> str:
    meta, S = run["meta"], run["summary"]
    ov = S["overall"]
    methods = [m for m in ["zero_shot", "translate_en", "few_shot", "turkishql_no_correction",
                           "turkishql_no_linking", "turkishql"] if m in ov]
    best = max(ov[m]["ex_strict"] for m in methods)
    t = ov.get("turkishql", {})
    fs = ov.get("few_shot", {})
    gp = S["by_difficulty"].get("turkishql", {})
    recs = {(r["method"], r["id"]): r for r in run["records"]}
    fail = recs.get(("turkishql", "q53"))
    group = os.environ.get("GROUP_NO", "⟨Grup No⟩")
    repo = os.environ.get("REPO_URL", "github.com/ata-sesli/llm-term-project")

    members = ", ".join(e(m.get("name", "")) for m in team) or "⟨takım üyeleri⟩"
    alt_rows = [[e(METHOD_LABELS.get(m, m)), bar(ov[m]["ex_strict"], ov[m]["ex_strict"] == best),
                 f"{ov[m]['ex_relaxed']:.1f}", f"{ov[m]['executable']:.0f}",
                 f"{ov[m]['latency_p50_ms'] / 1000:.1f} s", f"{ov[m]['avg_llm_calls']:.2f}"] for m in methods]
    diff_rows = [[e({"easy": "Kolay", "medium": "Orta", "hard": "Zor"}[k]), str(v["n"]), bar(v["ex_strict"]),
                  f"{v['ex_relaxed']:.1f}"] for k, v in gp.items()]
    abl = []
    for m in ["turkishql", "turkishql_no_linking", "turkishql_no_correction"]:
        if m in ov:
            abl.append([e(METHOD_LABELS[m]), f"{ov[m]['ex_strict']:.1f}", f"{ov[m]['avg_prompt_tokens']:.0f}",
                        f"{ov[m]['executable']:.0f}"])
    team_rows = [[e(m.get("name", "")), e(m.get("role", "")), e(m.get("component", "")), e(m.get("talk_part", ""))]
                 for m in team] or [["⟨…⟩", "⟨…⟩", c, "⟨…⟩"] for c in [
                     "Pipeline & düzeltme döngüsü", "Şema & değer bağlama", "Doğrulama & sandbox",
                     "Veri üretimi & test seti", "Değerlendirme & baseline'lar", "Streamlit UI & grafikler",
                     "Model servisi & maliyet/gecikme", "Literatür & mimari diyagram"]]

    if gain["price_in"] or gain["price_out"]:
        api = (f"<tr><td>API ile sorgu başı</td><td>{gain['avg_prompt_tokens']:.0f} × ${gain['price_in']}/1M + "
               f"{gain['avg_completion_tokens']:.0f} × ${gain['price_out']}/1M</td>"
               f"<td><b>${gain['cost_per_query']:.5f}</b></td></tr>"
               f"<tr><td>Aylık (günde {gain['per_day']} soru)</td><td>{gain['monthly_queries']} × "
               f"${gain['cost_per_query']:.5f}</td><td><b>${gain['monthly_cost']:.2f}</b></td></tr>")
    else:
        api = "<tr><td>API ile sorgu başı</td><td>token × fiyat</td><td>⟨--price-in / --price-out⟩</td></tr>"
    if gain["manual"]:
        manual = (f"<tr><td>Elle cevaplama (medyan, {len(gain['manual'])} soru)</td><td>{gain['manual_median_s']:.0f} s"
                  f" → {gain['tool_median_s']:.1f} s</td><td><b>{gain['speedup']:.0f}× hızlı</b></td></tr>")
    else:
        manual = "<tr><td>Elle cevaplama vs. TurkishQL</td><td>data/manual_timing.csv</td><td>⟨ölçüm⟩</td></tr>"

    fail_html = ""
    if fail:
        fail_html = (f'<div class="fail"><div class="q">“{e(fail["question"])}”</div>'
                     f'<pre>{e(fail["pred_sql"] or "")}</pre>'
                     '<p>Model şube+ürün gruplayıp tek bir <code>LIMIT 1</code> bıraktı; her şube için bir satır '
                     'yerine tüm zincir için bir satır döndü (doğrusu <code>RANK() OVER (PARTITION BY …)</code>).</p></div>')

    slides = [
        # 1 title
        f"""<section class="title"><div class="kicker">SWE015 · Final Projesi · Konu 6 – Text-to-SQL</div>
<h1>TurkishQL</h1><p class="sub">Türkçe sorulardan doğrulanmış, güvenli SQL'e</p>
<div class="team"><b>SQLinguistics</b> · {e(group)}</div><div class="members">{members}</div>
<div class="repo">{e(repo)}</div></section>""",
        # 2 problem
        """<section><h2>Problem ve hedef kullanıcı</h2><div class="cols"><div>
<h3>Kullanıcı</h3><p>Çok şubeli bir kafe/perakende zincirinin sahibi veya müdürü. Satış verisi veritabanında, ama SQL bilmiyor.
“Geçen ay hangi şube daha kârlıydı?” sorusu için analist bekliyor ya da Excel'e döküp pivot yapıyor.</p>
<h3>Hedef</h3><ul><li>Türkçe soru → çalışan, salt-okunur SQL → tablo + grafik</li>
<li>Veritabanına hiçbir yazma işlemi ulaşmamalı</li><li>Tüm baseline'lardan yüksek execution accuracy</li></ul></div>
<div><h3>Türkçe neden zor?</h3><ul>
<li>Eklemeli yapı: <i>şubelerimizdeki</i>, <i>kartıyla</i></li>
<li>I/ı – İ/i: SQLite <code>LOWER('İSTANBUL')</code> yanlış</li>
<li>Türkçe karaktersiz yazım: <i>nilufer subesi</i></li>
<li>Türkçe değerler ↔ İngilizce şema adları</li>
<li>İş terimleri: <i>ciro, kâr, sepet ortalaması</i></li>
<li>Göreli tarihler: <i>geçen ay, son 30 gün</i></li></ul></div></div></section>""",
        # 3 literature
        """<section><h2>Literatür</h2><table class="lit"><tbody>
<tr><td>Spider – Yu vd., EMNLP 2018</td><td>Çapraz-alan Text-to-SQL görevi ve execution tabanlı değerlendirme</td></tr>
<tr><td>BIRD – Li vd., NeurIPS 2023</td><td>Kirli değerler ve dış bilgi → değer bağlama + iş sözlüğü</td></tr>
<tr><td>RAT-SQL – Wang vd., ACL 2020</td><td>Açık şema bağlama adımı</td></tr>
<tr><td>DIN-SQL – Pourreza &amp; Rafiei, NeurIPS 2023</td><td>Ayrıştırılmış prompt + öz-düzeltme → düzeltme döngümüz</td></tr>
<tr><td>DAIL-SQL – Gao vd., PVLDB 2024</td><td>Prompt temsili ve örnek seçimi → dinamik few-shot</td></tr>
<tr><td>CHESS – Talaei vd., 2024</td><td>Değer erişimi + şema budama hattı, tasarımımıza en yakın</td></tr>
<tr><td>Qwen2.5-Coder – Hui vd., 2024</td><td>Yerelde çalıştırdığımız açık kaynak model</td></tr>
</tbody></table></section>""",
        # 4 alternatives
        f"""<section><h2>Alternatif yöntemler — hepsi ölçüldü</h2>
{table(["Yöntem", "EX strict %", "EX relaxed %", "Çalışır %", "p50 süre", "LLM çağrısı/soru"], alt_rows, "alt")}
<p class="note">Aynı model ({e(meta['model'])}), aynı {meta['n_questions']} soru, aynı güvenlik kontrolleri ·
çalıştırma <code>{e(meta['run_id'])}</code>. EX strict: sonuç kümesi altın SQL ile birebir aynı; relaxed: fazladan kolona izin.</p></section>""",
        # 5 architecture
        f"""<section class="arch"><h2>Teknik mimari</h2><div class="cols wide"><div>{FLOW}<p class="note">Tam diyagram: docs/assets/architecture.png (raporda).</p></div><div>
<h3>Model</h3>{table(["", ""], [["Ad", e(meta['model'])], ["Sağlayıcı", "Açık kaynak (Qwen), Ollama ile"],
                                   ["Precision", "4-bit (Q4_K_M GGUF)"], ["Nerede", "Yerel GPU – RTX 4050 6 GB"],
                                   ["Alternatif", "OpenAI-uyumlu herhangi bir API (.env)"]], "kv")}
<h3>Güvenlik katmanları</h3><ul><li>sqlglot AST: tek salt-okunur sorgu, tablo beyaz listesi</li>
<li>Değer doğrulama: literal DB'de var mı?</li><li>SQLite <code>mode=ro</code> + authorizer + zaman aşımı + satır limiti</li></ul>
</div></div></section>""",
        # 6 demo
        """<section><h2>Canlı demo</h2><div class="cols"><div><h3>Sorular (yeni girdi)</h3><ol>
<li>Geçen ay şubelere göre ciro <span class="tag">çubuk grafik</span></li>
<li>nilufer subesinde gecen ay en cok satilan 3 urun <span class="tag hard">zor: Türkçe karakter yok</span></li>
<li>Cheescake'in fiyatı kaç lira? <span class="tag hard">yazım hatası</span></li>
<li>Yöntem karşılaştırma: TurkishQL vs. few-shot</li></ol></div>
<div><h3>Ekranda gösterilenler</h3><ul><li>Soru → üretilen SQL → sonuç tablosu → grafik</li>
<li>Pipeline adımları: bağlanan tablolar, değer eşleşmeleri, düzeltme denemeleri</li>
<li>Süre, token ve maliyet</li><li>Değerlendirme sekmesi: ölçüm sonuçları</li></ul>
<p class="cmd"><code>streamlit run app.py</code></p></div></div></section>""",
        # 7 results
        f"""<section><h2>Sonuçlar</h2><div class="cols"><div><h3>Zorluğa göre (TurkishQL)</h3>
{table(["Zorluk", "n", "EX strict %", "relaxed %"], diff_rows)}
<h3>Ablation</h3>{table(["Varyant", "EX strict %", "Girdi token/soru", "Çalışır %"], abl)}</div>
<div><h3>Başarısız örnek</h3>{fail_html}</div></div></section>""",
        # 8 gain
        f"""<section><h2>Kazanç ve değer</h2><div class="kpis">
<div><b>{t.get('ex_strict', 0) - fs.get('ex_strict', 0):+.1f} pp</b><span>doğruluk, eski few-shot sisteme göre<br>
({t.get('ex_strict', 0):.1f} − {fs.get('ex_strict', 0):.1f})</span></div>
<div><b>{gain['latency_p50_s']:.1f} s</b><span>medyan cevap süresi<br>(p95 {gain['latency_p95_s']:.1f} s)</span></div>
<div><b>${gain['local_cost_per_query']:.2f}</b><span>yerel modelle sorgu başı maliyet<br>veri makineden çıkmıyor</span></div>
<div><b>0</b><span>veritabanına ulaşan yazma işlemi<br>(doğrulayıcı + authorizer)</span></div></div>
<table class="calc"><thead><tr><th>Kalem</th><th>Hesap</th><th>Değer</th></tr></thead><tbody>{api}{manual}</tbody></table></section>""",
        # 9 team
        f"""<section><h2>Takım ve roller</h2>{table(["Üye", "Rol", "Sahip olunan teknik bileşen", "Sunum / video"], team_rows)}
<p class="note">Her üyenin bir teknik bileşeni var; tablo paylaşılan Excel ile birebir aynı.</p></section>""",
        # 10 AI usage
        """<section><h2>Yapay zekâ kullanımı</h2>
<table class="ai"><thead><tr><th>Araç</th><th>Ne için</th><th>Nasıl kontrol edildi</th></tr></thead><tbody>
<tr><td>Claude Code</td><td>Eski projenin incelenmesi ve eksik listesi</td><td>Takım eski kodla karşılaştırdı</td></tr>
<tr><td>Claude Code</td><td>TurkishQL kodunun ilk sürümü, birim testleri, Streamlit arayüzü</td><td>Satır satır okundu, birim testler, elle demo soruları</td></tr>
<tr><td>Claude Code</td><td>Sentetik veri, 60 soruluk test seti, 24 few-shot örneği</td><td>Her altın SQL çalıştırılıp sonucu elle kontrol edildi</td></tr>
<tr><td>Claude Code</td><td>README, mimari, rapor ve sunum taslakları, aday kaynak listesi</td><td>Her kaynak açılıp doğrulandı, metin takımca yeniden yazıldı</td></tr>
<tr><td>Claude Code</td><td>İlk değerlendirme çalıştırmaları ve hata analizi</td><td>Takım değerlendirmeyi kendisi yeniden çalıştırdı</td></tr>
<tr><td>qwen2.5-coder:7b</td><td>Uygulamanın içinde SQL üretimi (ürünün kendisi)</td><td>Execution accuracy ile ölçüldü</td></tr>
</tbody></table><p class="note">Tam tablo: raporun 9. bölümü. Yapay zekânın ürettiği her şey takımın işi sayılır; her üye her bölümü açıklayabilir.</p></section>""",
    ]
    body = "\n".join(s.replace("<section", f'<section data-n="{i + 1}"', 1) for i, s in enumerate(slides))
    return f"""<!doctype html><html lang="tr"><head><meta charset="utf-8"><title>TurkishQL – Sunum</title>
<style>{CSS}</style></head><body>{body}</body></html>"""


CSS = """
@page { size: 1280px 720px; margin: 0; }
:root { --ink:#16232e; --muted:#5b6b78; --accent:#0f6e6e; --accent2:#d9822b; --line:#d9e1e7; --soft:#f2f6f8; }
* { box-sizing: border-box; }
html, body { margin:0; background:#fff; color:var(--ink); font-family: "Segoe UI", Arial, sans-serif; }
section { width:1280px; height:720px; padding:56px 72px 48px; position:relative; overflow:hidden;
  page-break-after: always; break-after: page; }
section::after { content: "TurkishQL · SQLinguistics   " attr(data-n) " / 10"; position:absolute; right:72px; bottom:22px;
  font-size:13px; color:var(--muted); white-space:pre; }
section::before { content:""; position:absolute; left:0; top:0; width:8px; height:100%; background:var(--accent); }
h1 { font-size:96px; margin:0; letter-spacing:-2px; color:var(--accent); }
h2 { font-size:38px; margin:0 0 26px; letter-spacing:-.5px; }
h3 { font-size:19px; margin:18px 0 8px; color:var(--accent); text-transform:uppercase; letter-spacing:.6px; }
p, li { font-size:19px; line-height:1.45; }
ul, ol { margin:0; padding-left:22px; } li { margin:4px 0; }
code, pre { font-family: Consolas, "Cascadia Mono", monospace; }
code { background:var(--soft); padding:1px 5px; border-radius:4px; font-size:.92em; }
.cols { display:grid; grid-template-columns: 1fr 1fr; gap:48px; }
.cols.wide { grid-template-columns: 1.25fr 1fr; gap:36px; }
table { border-collapse:collapse; width:100%; font-size:17px; }
th { text-align:left; font-size:13px; text-transform:uppercase; letter-spacing:.5px; color:var(--muted);
  border-bottom:2px solid var(--ink); padding:8px 10px; }
td { border-bottom:1px solid var(--line); padding:9px 10px; vertical-align:middle; }
.kv thead { display:none; } .kv td:first-child { color:var(--muted); width:34%; }
.bar { position:relative; height:24px; background:var(--soft); border-radius:4px; min-width:170px; }
.bar span { position:absolute; left:0; top:0; bottom:0; background:#9fb7c4; border-radius:4px; }
.bar span.best { background:var(--accent); }
.bar b { position:absolute; left:8px; top:2px; font-size:15px; color:#fff; text-shadow:0 0 3px rgba(0,0,0,.35); }
.alt td:first-child { font-weight:600; }
.note { font-size:14px; color:var(--muted); margin-top:16px; }
.title { display:flex; flex-direction:column; justify-content:center; padding-left:110px; }
.title .kicker { font-size:18px; color:var(--muted); text-transform:uppercase; letter-spacing:1.5px; }
.title .sub { font-size:30px; margin:6px 0 40px; }
.title .team { font-size:24px; } .title .members { font-size:18px; color:var(--muted); margin-top:8px; max-width:1000px; }
.title .repo { position:absolute; bottom:56px; left:110px; font-size:16px; color:var(--accent); }
.lit td:first-child { font-weight:600; width:40%; } .lit td { font-size:18px; padding:11px 10px; }
.flow { position:relative; display:flex; flex-direction:column; gap:7px; padding-right:190px; }
.flow .st { position:relative; background:var(--soft); border-left:4px solid var(--accent); border-radius:4px;
  padding:6px 12px; font-size:17px; font-weight:600; }
.flow .st small { display:block; font-weight:400; font-size:13px; color:var(--muted); }
.flow .st:not(:last-of-type)::after { content:"▼"; position:absolute; left:18px; bottom:-12px; font-size:10px;
  color:var(--accent); z-index:1; }
.flow .st.user { border-left-color:var(--ink); background:#e6ecef; }
.flow .st.llm { border-left-color:var(--accent2); background:#fbeee0; }
.flow .loop { position:absolute; right:0; top:236px; width:176px; height:170px; border:2px dashed var(--accent2);
  border-left:none; border-radius:0 10px 10px 0; padding:40px 10px 0 16px; font-size:15px; font-weight:600;
  color:var(--accent2); }
.flow .loop small { display:block; font-weight:400; font-size:12.5px; color:var(--muted); }
.diagram { height:590px; display:flex; align-items:flex-start; justify-content:center; }
.diagram svg { max-height:590px; max-width:100%; height:auto; width:auto; }
.arch h3:first-child { margin-top:0; }
.tag { display:inline-block; font-size:13px; background:var(--soft); color:var(--accent); padding:2px 8px;
  border-radius:10px; margin-left:6px; vertical-align:middle; }
.tag.hard { color:#fff; background:var(--accent2); }
.cmd { margin-top:28px; font-size:20px; }
.fail { background:var(--soft); border-left:4px solid var(--accent2); padding:14px 18px; border-radius:4px; }
.fail .q { font-size:19px; font-weight:600; margin-bottom:8px; }
.fail pre { font-size:12.5px; white-space:pre-wrap; background:#fff; padding:10px; border-radius:4px; margin:8px 0;
  max-height:230px; overflow:hidden; }
.fail p { font-size:16px; margin:6px 0 0; }
.kpis { display:grid; grid-template-columns:repeat(4, 1fr); gap:20px; margin-bottom:34px; }
.kpis div { background:var(--soft); border-radius:8px; padding:20px; }
.kpis b { display:block; font-size:40px; color:var(--accent); letter-spacing:-1px; }
.kpis span { font-size:15px; color:var(--muted); line-height:1.4; }
.calc td:last-child { width:22%; } .ai td { font-size:15.5px; padding:8px 10px; }
.ai td:first-child { font-weight:600; white-space:nowrap; }
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path)
    ap.add_argument("--price-in", type=float, default=settings.price_input_per_1m)
    ap.add_argument("--price-out", type=float, default=settings.price_output_per_1m)
    ap.add_argument("--per-day", type=int, default=20)
    ap.add_argument("--skip-diagram", action="store_true", help="reuse docs/assets/architecture.svg")
    a = ap.parse_args()

    browser = find_browser()
    svg_path = ASSETS / "architecture.svg"
    if not a.skip_diagram or not svg_path.exists():
        export_diagram(browser)
    diagram = svg_path.read_text(encoding="utf-8")
    diagram = re.sub(r'\s(width|height)="[^"]*"', "", diagram, count=2)
    diagram = re.sub(r'style="max-width:[^"]*"', "", diagram, count=1)

    path = a.run or latest_run()
    run = json.loads(path.read_text(encoding="utf-8"))
    gain = compute(run, load_manual(), a.price_in, a.price_out, a.per_day)
    SLIDES.mkdir(parents=True, exist_ok=True)
    html_path = SLIDES / "slides.html"
    html_path.write_text(build_slides(run, gain, load_team(), diagram), encoding="utf-8")
    pdf = SLIDES / "TurkishQL_Sunum.pdf"
    run_browser(browser, "--no-pdf-header-footer", "--virtual-time-budget=5000", f"--print-to-pdf={pdf}",
                html_path.as_uri())
    print(f"slides: {html_path.relative_to(ROOT)}, {pdf.relative_to(ROOT)} (from {path.name})")


if __name__ == "__main__":
    main()
