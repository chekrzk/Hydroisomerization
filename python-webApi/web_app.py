from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hydroiso.config import ConfigurationError, apply_overrides, load_config
from hydroiso.interactive import (
    center_surface_figure, conversion_figure, diffusivity_figure, load_tables,
    multi_line_figure, profiles_figure, species_columns, thiele_figure,
)
from hydroiso.results import discover_runs, safe_run_directory
from hydroiso.runner import DEFAULT_BUILD_DIR, execute

PLOT_CONFIG = {"scrollZoom": True, "displaylogo": False, "responsive": True}

st.set_page_config(page_title="Hydroisomerization V1", page_icon="⚗️", layout="wide")
st.markdown("""
<style>
html, body, [class*="css"] { font-size: 16px; }
label, [data-testid="stWidgetLabel"] { font-size: 14px !important; }
.block-container { max-width: 1500px; padding-top: 1.4rem; }
.warning-card { padding: .8rem 1rem; border-left: 4px solid #e6a700; background: rgba(230,167,0,.10); }
</style>
""", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def cached_tables(path: str, signature: float) -> dict[str, pd.DataFrame]:
    del signature
    return load_tables(Path(path))


def advanced_overrides(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def run_form(base: dict) -> None:
    st.subheader("Новый расчёт")
    st.caption("Параметры формы накладываются поверх config.yaml. Дополнительные поля можно задать как path=value.")
    output_mode = st.radio(
        "Как задать сохраняемые моменты времени расчёта",
        ["Шаг Δt", "Количество точек"],
        horizontal=True,
        key="output_mode_selector",
        help=(
            "Определяет строки времени в CSV и точки на временных графиках. "
            "Это не внутренний шаг CVODE: решатель выбирает его самостоятельно."
        ),
    )
    with st.form("calculation"):
        left, middle, right = st.columns(3)
        with left:
            run_name = st.text_input("Имя расчёта", value=str(base["run_name"]))
            temperature_c = st.number_input("Температура, °C", value=float(base["conditions"]["temperature"]["value"])-273.15, step=5.0)
            pressure_mpa = st.number_input("Давление, МПа", min_value=0.001, value=float(base["conditions"]["pressure"]["value"])/1e6)
            radius_mm = st.number_input("Радиус гранулы, мм", min_value=0.001, value=float(base["pellet"]["radius"]["value"])*1e3, format="%.5f")
        with middle:
            porosity = st.number_input("Пористость", min_value=0.001, max_value=0.999, value=float(base["pellet"]["porosity"]["value"]), format="%.5f")
            tortuosity = st.number_input("Извилистость", min_value=0.01, value=float(base["pellet"]["tortuosity"]["value"]), format="%.5f")
            radial_cells = st.number_input("Радиальных ячеек", min_value=2, value=int(base["numerics"]["spatial"]["radial_cells"]), step=1)
            diffusion = st.selectbox("Модель диффузии", ["liquid_molecular", "knudsen"], index=0 if base["diffusion"]["model"] == "liquid_molecular" else 1)
        with right:
            t_end = st.number_input("Конечное время, с", min_value=1e-12, value=float(base["numerics"]["time"]["end_time"]["value"]), format="%.6g")
            if output_mode == "Шаг Δt":
                output_interval = st.number_input(
                    "Интервал сохранения результатов Δt, с", min_value=1e-12,
                    value=float(base["numerics"]["time"]["output_interval"]["value"]), format="%.6g",
                    help="Через какой интервал времени записывать очередную строку в CSV.",
                )
                output_points = None
            else:
                output_points = st.number_input(
                    "Количество сохраняемых временных точек", min_value=2, value=101, step=1,
                    help="Включает начальную и конечную точки расчёта.",
                )
                output_interval = None
            max_step = st.number_input(
                "Максимальный внутренний шаг CVODE, с", min_value=1e-12,
                value=float(base["numerics"]["solver"]["max_step"]["value"]), format="%.6g",
                help="Ограничивает внутренние шаги интегратора и влияет на вычисление, но не задаёт строки CSV.",
            )
            y_c16 = st.number_input("Мольная доля n-C16H34", min_value=0.0, max_value=1.0, value=float(base["bulk"]["mole_fractions"]["C1"]), format="%.6f")
            y_h2 = st.number_input("Мольная доля H₂", min_value=0.0, max_value=1.0, value=float(base["bulk"]["mole_fractions"]["C4"]), format="%.6f")
        advanced = st.text_area("Дополнительные переопределения (по одному path=value на строку)", placeholder="kinetics.acid_sites.activity.value=1.0")
        skip_build = st.checkbox("Не пересобирать Fortran", value=(ROOT / DEFAULT_BUILD_DIR / "hydroiso_v1.exe").exists())
        submitted = st.form_submit_button("Запустить расчёт", type="primary")
    if not submitted:
        return
    try:
        if abs(y_c16+y_h2-1.0) > 1e-10:
            raise ConfigurationError("Сейчас в форме ненулевые только C1 и H₂: их мольные доли должны давать 1.")
        start = float(base["numerics"]["time"]["start_time"]["value"])
        interval = float(output_interval) if output_points is None else (float(t_end)-start)/(int(output_points)-1)
        overrides = [
            f"run_name={run_name}", f"conditions.temperature.value={temperature_c+273.15}",
            f"conditions.pressure.value={pressure_mpa*1e6}", f"pellet.radius.value={radius_mm/1e3}",
            f"pellet.porosity.value={porosity}", "pellet.porosity.mode=user_defined",
            f"pellet.tortuosity.value={tortuosity}", f"numerics.spatial.radial_cells={int(radial_cells)}",
            f"numerics.time.end_time.value={t_end}", f"numerics.time.output_interval.value={interval}",
            f"numerics.solver.max_step.value={max_step}", f"bulk.mole_fractions.C1={y_c16}",
            f"bulk.mole_fractions.C4={y_h2}", f"diffusion.model={diffusion}",
            f"conditions.pellet_phase_model.value={'gas' if diffusion == 'knudsen' else 'liquid_filled_pores'}",
        ] + advanced_overrides(advanced)
        data = apply_overrides(base, overrides)
        with st.spinner("Fortran выполняет расчёт…"):
            directory = execute(ROOT, data, ROOT / DEFAULT_BUILD_DIR, skip_build=skip_build)
        st.session_state["selected_run"] = directory.name
        cached_tables.clear()
        st.success(f"Готово: {directory.name}")
    except (ConfigurationError, RuntimeError, OSError, ValueError) as error:
        st.error(str(error))


def results_view() -> None:
    runs = discover_runs(ROOT / "results")
    if not runs:
        st.info("Завершённых расчётов пока нет.")
        return
    names = [item["name"] for item in runs]
    preferred = st.session_state.get("selected_run")
    index = names.index(preferred) if preferred in names else 0
    selected = st.selectbox("Сохранённый расчёт", names, index=index)
    directory = safe_run_directory(ROOT / "results", selected)
    signature = max(path.stat().st_mtime for path in directory.glob("*.csv"))
    tables = cached_tables(str(directory), signature)
    config = yaml.safe_load((directory / "normalized_config.yaml").read_text(encoding="utf-8"))
    metadata = json.loads((directory / "run_complete.json").read_text(encoding="utf-8"))
    averages, profiles = tables["averages"], tables["profiles"]
    conversion = tables.get("conversion")
    cols = st.columns(4)
    cols[0].metric("Последнее время", f"{averages['time_s'].iloc[-1]:g} с")
    cols[1].metric("Временных точек", f"{averages['time_s'].nunique()}")
    cols[2].metric("Радиальных ячеек", f"{profiles['cell'].nunique()}")
    if conversion is not None:
        cols[3].metric("Конверсия C16", f"{100*conversion['conversion_C16'].iloc[-1]:.3g} %")
    if metadata.get("warning"):
        st.markdown(f'<div class="warning-card">⚠️ {metadata["warning"]}</div>', unsafe_allow_html=True)
    all_species = species_columns(profiles)
    default_species = [name for name in ("n-C16H34", "mono-iso-C16H34", "H2") if name in all_species]
    chosen = st.multiselect("Вещества на графиках", all_species, default=default_species)
    if not chosen:
        st.warning("Выберите хотя бы одно вещество.")
        return
    available_times = profiles["time_s"].drop_duplicates().tolist()
    default_times = list(dict.fromkeys([available_times[0], available_times[len(available_times)//2], available_times[-1]]))
    selected_times = st.multiselect(
        "Срезы времени только для графика радиальных профилей",
        available_times,
        default=default_times,
        help=(
            "Это фильтр отображения уже рассчитанных CSV. Он не запускает расчёт и не меняет его точность. "
            "Частота вычисляемых/сохраняемых точек задаётся во вкладке «Новый расчёт»."
        ),
    )
    overview, transport, diagnostics, raw = st.tabs(["Концентрации", "Кинетика и перенос", "Диагностика", "Таблицы"])
    with overview:
        st.subheader("Центр и поверхность гранулы во времени")
        st.caption(
            "Главный график center_vs_surface: сравниваются внутренняя ячейка у оси цилиндра "
            "и наружная ячейка у поверхности. Используются все сохранённые моменты времени."
        )
        st.plotly_chart(center_surface_figure(profiles, chosen), width="stretch", config=PLOT_CONFIG)
        st.subheader("Радиальные профили в выбранные моменты")
        if selected_times:
            st.plotly_chart(profiles_figure(profiles, chosen, selected_times), width="stretch", config=PLOT_CONFIG)
        st.subheader("Средние концентрации внутри гранулы")
        st.plotly_chart(multi_line_figure(averages, chosen, "Средняя концентрация, моль/м³"), width="stretch", config=PLOT_CONFIG)
        if conversion is not None:
            st.subheader("Конверсия n-C16H34")
            st.plotly_chart(conversion_figure(conversion), width="stretch", config=PLOT_CONFIG)
    with transport:
        rates = tables["rates"]
        rate_columns = [name for name in rates if name.startswith("R")]
        eta_columns = [name for name in rates if name.startswith("eta_")]
        st.subheader("Скорости реакций R1–R15")
        st.plotly_chart(multi_line_figure(rates, rate_columns, "Скорость, моль/(м³·с)", symlog_hint=True), width="stretch", config=PLOT_CONFIG)
        st.subheader("Факторы эффективности реакций")
        st.plotly_chart(multi_line_figure(rates, eta_columns, "Фактор эффективности η"), width="stretch", config=PLOT_CONFIG)
        st.subheader("Потоки через поверхность гранулы")
        st.plotly_chart(multi_line_figure(tables["fluxes"], chosen, "Поверхностный поток, моль/(м²·с)"), width="stretch", config=PLOT_CONFIG)
        if "sources" in tables:
            st.subheader("Средние источники и стоки веществ")
            st.plotly_chart(multi_line_figure(tables["sources"], chosen, "Источник, моль/(м³·с)", symlog_hint=True), width="stretch", config=PLOT_CONFIG)
        if "diffusivities" in tables:
            st.subheader("Эффективные коэффициенты диффузии")
            st.plotly_chart(diffusivity_figure(tables["diffusivities"], chosen), width="stretch", config=PLOT_CONFIG)
    with diagnostics:
        st.subheader("Балансовые невязки")
        st.plotly_chart(multi_line_figure(tables["balances"], [c for c in tables["balances"] if c != "time_s"], "Балансовая невязка"), width="stretch", config=PLOT_CONFIG)
        if "thiele" in tables:
            st.subheader("Проверка фактора эффективности через модуль Тиле")
            st.plotly_chart(thiele_figure(tables["thiele"]), width="stretch", config=PLOT_CONFIG)
        st.dataframe(tables["solver"], width="stretch")
        st.code(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), language="yaml")
    with raw:
        choice = st.selectbox("Таблица", list(tables))
        st.dataframe(tables[choice], width="stretch", height=520)
        st.download_button("Скачать CSV", tables[choice].to_csv(index=False).encode("utf-8"), file_name=f"{choice}.csv", mime="text/csv")


st.title("Hydroisomerization V1")
st.write("Локальная панель расчёта и интерактивного анализа пористой цилиндрической гранулы.")
try:
    baseline = load_config(ROOT / "config.yaml")
except (ConfigurationError, OSError) as exc:
    st.error(f"Не удалось загрузить config.yaml: {exc}")
    st.stop()

new_tab, saved_tab = st.tabs(["Новый расчёт", "Открыть результаты"])
with new_tab:
    run_form(baseline)
with saved_tab:
    results_view()
