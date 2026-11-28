"""TurkishQL - Streamlit interface.   Run:  streamlit run app.py"""
from __future__ import annotations

import json

import altair as alt
import pandas as pd
import streamlit as st

from turkishql.catalog import GLOSSARY, TABLES
from turkishql.config import ROOT_DIR, settings
from turkishql.db import ensure_database, execute
from turkishql.pipeline import METHODS, Pipeline, PipelineResult

st.set_page_config(page_title="TurkishQL", page_icon="🗄️", layout="wide")

EXAMPLES = [
    "Geçen ay en çok satan 5 ürün hangileri?",
    "2026 yılında şubelere göre aylık ciro",
    "Kadıköy şubesinin bu yılki cirosu ne kadar?",
    "nilufer subesinde odeme yontemlerinin dagilimi",
    "Kategorilere göre brüt kâr",
    "Altın üyelerin ortalama sepet tutarı, Standart üyelerden yüksek mi?",
    "Hangi saatlerde daha çok online sipariş geliyor?",
    "Cheescake'in 2025 ve 2026 satış adetlerini karşılaştır",
]


@st.cache_resource(show_spinner=False)
def get_pipeline() -> Pipeline:
    ensure_database()
    return Pipeline()


# ---------------------------------------------------------------- rendering helpers
def render_chart(res: PipelineResult, df: pd.DataFrame, key: str) -> None:
    spec = res.chart
    if spec is None or spec.kind == "none" or df.empty:
        st.caption(f"Grafik yok: {spec.reason if spec else '-'}")
        return
    if spec.kind == "metric":
        val = df.iloc[0, 0]
        st.metric(spec.y[0], f"{val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                  if isinstance(val, float) else f"{val:,}".replace(",", "."))
        return
    long = df.melt(id_vars=[spec.x], value_vars=spec.y, var_name="seri", value_name="değer")
    long[spec.x] = long[spec.x].astype(str)
    base = alt.Chart(long)
    if spec.kind == "line":
        chart = base.mark_line(point=True).encode(
            x=alt.X(f"{spec.x}:O", title=spec.x), y=alt.Y("değer:Q", title=", ".join(spec.y)),
            color=alt.Color("seri:N", legend=alt.Legend(orient="bottom") if len(spec.y) > 1 else None),
            tooltip=[spec.x, "seri", "değer"])
        # a second categorical column (e.g. branch per month) becomes the colour
        extra = [c for c in df.columns if c not in (spec.x, *spec.y) and not pd.api.types.is_numeric_dtype(df[c])]
        if extra and len(spec.y) == 1:
            long2 = df.rename(columns={spec.y[0]: "değer"})
            long2[spec.x] = long2[spec.x].astype(str)
            chart = alt.Chart(long2).mark_line(point=True).encode(
                x=alt.X(f"{spec.x}:O", title=spec.x), y=alt.Y("değer:Q", title=spec.y[0]),
                color=alt.Color(f"{extra[0]}:N", legend=alt.Legend(orient="bottom")),
                tooltip=[spec.x, extra[0], "değer"])
    else:
        chart = base.mark_bar().encode(
            x=alt.X(f"{spec.x}:N", sort="-y" if len(spec.y) == 1 else None, title=spec.x,
                    axis=alt.Axis(labelAngle=-35)),
            y=alt.Y("değer:Q", title=", ".join(spec.y)),
            color=alt.Color("seri:N", legend=alt.Legend(orient="bottom") if len(spec.y) > 1 else None),
            xOffset="seri:N" if len(spec.y) > 1 else alt.Undefined,
            tooltip=[spec.x, "seri", "değer"])
    st.altair_chart(chart.properties(height=320), width="stretch", key=f"chart-{key}")


def render_trace(res: PipelineResult) -> None:
    t = res.timings_ms
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Toplam süre", f"{t.get('total', 0) / 1000:.2f} sn")
    c2.metric("LLM çağrısı", res.llm_calls)
    c3.metric("Token (girdi/çıktı)", f"{res.prompt_tokens}/{res.completion_tokens}")
    c4.metric("Tahmini maliyet", f"${res.cost_usd:.5f}")

    if res.translated_question:
        st.markdown(f"**İngilizce çeviri:** {res.translated_question}")
    if res.linking:
        lk = res.linking
        st.markdown("**1. Schema linking**")
        if lk["fallback_full_schema"]:
            st.write("Eşleşen tablo bulunamadı → tam şema kullanıldı.")
        else:
            st.write("Seçilen tablolar: " + ", ".join(f"`{x}`" for x in lk["tables"]) +
                     (f"  (JOIN için eklenen: {', '.join(lk['join_tables'])})" if lk["join_tables"] else ""))
        if lk["matched_tables"]:
            st.write("Eşleşen kelimeler: " + "; ".join(f"`{k}` ← {', '.join(v)}" for k, v in lk["matched_tables"].items()))
        if lk["values"]:
            st.write("Değer eşleşmeleri: " + "; ".join(
                f"`{v['table']}.{v['column']} = '{v['value']}'` ← \"{v['matched_text']}\"" + (" (yazım düzeltme)" if v["fuzzy"] else "")
                for v in lk["values"]))
        if lk["glossary"]:
            st.write("İş sözlüğü: " + " | ".join(lk["glossary"]))
    if res.examples_used:
        st.markdown("**2. Prompt'a eklenen örnekler:** " + " · ".join(f"_{q}_" for q in res.examples_used))
    st.markdown("**3. Üretim, doğrulama ve düzeltme denemeleri**")
    for i, a in enumerate(res.attempts, 1):
        status = ("❌ doğrulama: " + "; ".join(a.validation_errors)) if a.validation_errors else (
            f"❌ çalıştırma: {a.execution_error}" if a.execution_error else f"✅ {a.row_count} satır")
        st.markdown(f"Deneme {i} · `{a.stage}` · {status}")
        st.code(a.sql or "(boş)", language="sql")
    with st.expander("LLM'e gönderilen prompt"):
        for m in res.prompt:
            st.markdown(f"**{m['role']}**")
            st.text(m["content"])
    st.caption("Süreler (ms): " + ", ".join(f"{k}={v:.0f}" for k, v in t.items()))


def render_result(res: PipelineResult, key: str, compact: bool = False) -> None:
    st.markdown(f"**Soru:** {res.question}")
    if res.answer:
        st.info(res.answer)
    st.markdown("**Üretilen SQL**")
    st.code(res.sql or "-- SQL üretilemedi", language="sql")
    if not res.ok:
        st.error(f"Sorgu çalıştırılamadı: {res.error}")
        err = res.error or ""
        if any(k in err for k in ("Connection", "NotFound", "Authentication", "PermissionDenied")):
            st.warning(f"LLM sunucusuna ulaşılamadı veya model bulunamadı ({settings.llm_base_url}, "
                       f"model `{settings.llm_model}`). `.env` dosyasındaki LLM_BASE_URL / LLM_API_KEY / LLM_MODEL "
                       f"ayarlarını kontrol edin. Ollama kullanıyorsanız: `ollama pull {settings.llm_model}`")
    else:
        df = pd.DataFrame(res.rows, columns=res.columns)
        if compact:
            st.dataframe(df, width="stretch", hide_index=True, height=220)
            render_chart(res, df, key)
        else:
            left, right = st.columns([1, 1])
            with left:
                st.markdown(f"**Sonuç tablosu** ({len(df)} satır{', ilk ' + str(settings.max_rows) if res.truncated else ''})")
                st.dataframe(df, width="stretch", hide_index=True)
                st.download_button("CSV indir", df.to_csv(index=False).encode("utf-8-sig"),
                                   file_name="turkishql_sonuc.csv", mime="text/csv", key=f"dl-{key}")
            with right:
                st.markdown("**Grafik**")
                render_chart(res, df, key)
    with st.expander("Pipeline adımları (linking, denemeler, süre, maliyet)", expanded=False):
        render_trace(res)


# ---------------------------------------------------------------- layout
pipeline = get_pipeline()
st.session_state.setdefault("history", [])
st.session_state.setdefault("question", EXAMPLES[0])

with st.sidebar:
    st.title("🗄️ TurkishQL")
    st.caption("Türkçe sorudan SQL'e · SQLinguistics")
    method = st.selectbox("Yöntem", list(METHODS), format_func=lambda m: f"{m} — {METHODS[m]}")
    summarize = st.toggle("Sonucu Türkçe özetle (ek LLM çağrısı)", value=True)
    st.divider()
    st.markdown("**Örnek sorular**")
    for q in EXAMPLES:
        if st.button(q, width="stretch"):
            st.session_state.question = q
    st.divider()
    st.caption(f"Model: `{pipeline.model.name}`  \nEndpoint: `{settings.llm_base_url}`  \n"
               f"Referans tarih (bugün): `{settings.reference_date}`")

tab_ask, tab_cmp, tab_eval, tab_schema = st.tabs(["💬 Soru sor", "⚖️ Yöntem karşılaştırma", "📊 Değerlendirme", "🧭 Veritabanı"])

with tab_ask:
    st.subheader("Verinize Türkçe soru sorun")
    st.caption("Kurgusal bir kahve & fırın zincirinin satış veritabanı (8 şube, 2025-01-01 → 2026-11-30).")
    with st.form("ask"):
        q = st.text_area("Soru", key="question", height=80, label_visibility="collapsed",
                         placeholder="Örn. Geçen ay İstanbul şubelerinin cirosu ne kadardı?")
        submitted = st.form_submit_button("Sorgula", type="primary")
    if submitted and q.strip():
        with st.spinner("SQL üretiliyor, doğrulanıyor ve çalıştırılıyor..."):
            res = pipeline.run(q, method=method, summarize=summarize)
        st.session_state.history.insert(0, res)
    if st.session_state.history:
        render_result(st.session_state.history[0], key="current")
        if len(st.session_state.history) > 1:
            st.divider()
            st.markdown("**Önceki sorular**")
            for i, old in enumerate(st.session_state.history[1:10], 1):
                with st.expander(f"{old.question}  ·  {old.method}  ·  {'✅' if old.ok else '❌'}"):
                    render_result(old, key=f"hist-{i}", compact=True)

with tab_cmp:
    st.subheader("Aynı soruyu farklı yöntemlerle çalıştır")
    cq = st.text_input("Soru", value=st.session_state.question, key="cmp_q")
    chosen = st.multiselect("Yöntemler", list(METHODS), default=["turkishql", "few_shot", "zero_shot"])
    if st.button("Karşılaştır", type="primary") and cq.strip():
        cols = st.columns(len(chosen) or 1)
        for col, m in zip(cols, chosen):
            with col:
                st.markdown(f"### {m}")
                st.caption(METHODS[m])
                with st.spinner(m):
                    r = pipeline.run(cq, method=m)
                st.caption(f"{r.timings_ms.get('total', 0) / 1000:.2f} sn · {r.llm_calls} LLM çağrısı · "
                           f"{r.corrections} düzeltme · {r.prompt_tokens + r.completion_tokens} token")
                render_result(r, key=f"cmp-{m}", compact=True)

with tab_eval:
    st.subheader("Test seti değerlendirme sonuçları")
    st.caption("Sonuçlar `python -m turkishql.evaluation.run` ile üretilir ve `results/` klasörüne yazılır.")
    files = sorted((ROOT_DIR / "results").glob("*.json"), reverse=True)
    if not files:
        st.info("Henüz değerlendirme çalıştırılmadı. Terminalde: `python -m turkishql.evaluation.run`")
    else:
        f = st.selectbox("Çalıştırma", files, format_func=lambda p: p.stem)
        data = json.loads(f.read_text(encoding="utf-8"))
        meta, summ = data["meta"], data["summary"]
        st.caption(f"Model: `{meta['model']}` · {meta['n_questions']} soru · süre {meta.get('wall_time_s', '?')} sn")
        overall = pd.DataFrame(summ["overall"]).T.reset_index(names="yöntem")
        st.dataframe(overall, width="stretch", hide_index=True)
        acc = overall.melt(id_vars="yöntem", value_vars=["ex_strict", "ex_relaxed", "executable"],
                           var_name="metrik", value_name="yüzde")
        st.altair_chart(alt.Chart(acc).mark_bar().encode(
            x=alt.X("yöntem:N", sort="-y", axis=alt.Axis(labelAngle=-20)), y="yüzde:Q", color="metrik:N",
            xOffset="metrik:N", tooltip=["yöntem", "metrik", "yüzde"]).properties(height=320),
            width="stretch")
        diff = pd.DataFrame([{"yöntem": m, "zorluk": d, "ex_strict": v["ex_strict"]}
                             for m, dd in summ["by_difficulty"].items() for d, v in dd.items()])
        st.altair_chart(alt.Chart(diff).mark_bar().encode(
            x=alt.X("zorluk:N", sort=["easy", "medium", "hard"]), y="ex_strict:Q", color="yöntem:N",
            xOffset="yöntem:N", tooltip=["yöntem", "zorluk", "ex_strict"]).properties(height=280),
            width="stretch")
        recs = pd.DataFrame(data["records"])
        m_sel = st.selectbox("Yöntemin tahminleri", list(summ["overall"]))
        st.dataframe(recs[recs.method == m_sel][["id", "difficulty", "category", "question", "ex_strict",
                                                  "ex_relaxed", "corrections", "latency_ms", "pred_sql", "error"]],
                     width="stretch", hide_index=True)

with tab_schema:
    st.subheader("Veritabanı şeması")
    for t in TABLES:
        n = execute(f"SELECT COUNT(*) FROM {t.name}").rows[0][0]
        with st.expander(f"`{t.name}` — {t.description} ({n:,} satır)".replace(",", ".")):
            st.dataframe(pd.DataFrame([{"kolon": c.name, "tip": c.type, "açıklama": c.description,
                                        "ilişki": c.fk or ("PK" if c.pk else ""),
                                        "eş anlamlılar": ", ".join(c.synonyms)} for c in t.columns]),
                         width="stretch", hide_index=True)
            prev = execute(f"SELECT * FROM {t.name} LIMIT 5")
            st.dataframe(pd.DataFrame(prev.rows, columns=prev.columns), width="stretch", hide_index=True)
    st.markdown("**İş sözlüğü**")
    for triggers, definition, _ in GLOSSARY:
        st.markdown(f"- _{', '.join(x.rstrip('$') for x in triggers[:3])}_: {definition}")
