from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


SPECIES_FILES = {
    "profiles": "profiles.csv",
    "averages": "averages.csv",
    "rates": "reaction_rates.csv",
    "fluxes": "surface_fluxes.csv",
    "sources": "average_sources.csv",
    "balances": "balance_residuals.csv",
    "diffusivities": "effective_diffusivities.csv",
    "solver": "solver_statistics.csv",
    "conversion": "conversion.csv",
    "thiele": "thiele_diagnostic.csv",
}


def load_tables(run_directory: Path) -> dict[str, pd.DataFrame]:
    return {
        key: pd.read_csv(run_directory / filename)
        for key, filename in SPECIES_FILES.items()
        if (run_directory / filename).exists()
    }


def species_columns(frame: pd.DataFrame) -> list[str]:
    return [column for column in frame.columns if column not in {"time_s", "cell", "r_m"}]


def profiles_figure(frame: pd.DataFrame, species: Iterable[str], requested_times: Iterable[float]) -> go.Figure:
    chosen = list(species)
    figure = make_subplots(rows=len(chosen), cols=1, shared_xaxes=True, subplot_titles=chosen)
    available = frame["time_s"].drop_duplicates().to_numpy()
    times = list(dict.fromkeys(float(available[np.argmin(abs(available-float(value)))]) for value in requested_times))
    for row, name in enumerate(chosen, 1):
        for time in times:
            subset = frame[np.isclose(frame["time_s"], time)]
            figure.add_trace(go.Scatter(
                x=subset["r_m"]*1e3, y=subset[name], mode="lines+markers",
                name=f"{name}, t={time:g} с", legendgroup=f"t{time:g}",
                hovertemplate="r=%{x:.5g} мм<br>C=%{y:.6g} моль/м³<extra></extra>",
            ), row=row, col=1)
        figure.update_yaxes(title_text="моль/м³", row=row, col=1)
    figure.update_xaxes(title_text="Радиус, мм", row=len(chosen), col=1)
    return _finish(figure, max(430, 270*len(chosen)))


def center_surface_figure(frame: pd.DataFrame, species: Iterable[str]) -> go.Figure:
    chosen = list(species)
    center = frame.loc[frame.groupby("time_s")["cell"].idxmin()]
    surface = frame.loc[frame.groupby("time_s")["cell"].idxmax()]
    figure = make_subplots(rows=len(chosen), cols=1, shared_xaxes=True, subplot_titles=chosen)
    for row, name in enumerate(chosen, 1):
        for subset, label in ((center, "внутренняя ячейка"), (surface, "наружная ячейка")):
            figure.add_trace(go.Scatter(
                x=subset["time_s"], y=subset[name], mode="lines+markers", name=f"{name}: {label}",
                hovertemplate="t=%{x:.6g} с<br>C=%{y:.6g} моль/м³<extra></extra>",
            ), row=row, col=1)
        figure.update_yaxes(title_text="моль/м³", row=row, col=1)
    figure.update_xaxes(title_text="Время, с", row=len(chosen), col=1)
    return _finish(figure, max(430, 270*len(chosen)))


def multi_line_figure(
    frame: pd.DataFrame, columns: Iterable[str], y_title: str, *, log_x: bool = False,
    symlog_hint: bool = False,
) -> go.Figure:
    figure = go.Figure()
    for name in columns:
        values = pd.to_numeric(frame[name], errors="coerce").replace([np.inf, -np.inf], np.nan)
        if values.notna().any():
            figure.add_trace(go.Scatter(
                x=frame["time_s"], y=values, mode="lines+markers", name=name,
                hovertemplate=f"{name}<br>t=%{{x:.6g}} с<br>y=%{{y:.6g}}<extra></extra>",
            ))
    figure.update_xaxes(title="Время, с", type="log" if log_x else "linear")
    figure.update_yaxes(title=y_title)
    if symlog_hint:
        figure.add_annotation(text="Plotly не имеет symlog; масштаб оставлен линейным.", xref="paper", yref="paper", x=1, y=1.08, showarrow=False)
    return _finish(figure, 500)


def conversion_figure(frame: pd.DataFrame) -> go.Figure:
    figure = go.Figure(go.Scatter(
        x=frame["time_s"], y=100.0*frame["conversion_C16"], mode="lines+markers", name="Конверсия C16",
        hovertemplate="t=%{x:.6g} с<br>X=%{y:.5g}%<extra></extra>",
    ))
    figure.update_xaxes(title="Время, с")
    figure.update_yaxes(title="Конверсия, %")
    return _finish(figure, 440)


def diffusivity_figure(frame: pd.DataFrame, species: Iterable[str]) -> go.Figure:
    subset = frame[frame["species"].isin(list(species))]
    figure = go.Figure(go.Bar(
        x=subset["species"], y=subset["effective_diffusivity_m2_s"], name="Dₑff",
        hovertemplate="%{x}<br>Dₑff=%{y:.6g} м²/с<extra></extra>",
    ))
    figure.update_xaxes(title="Вещество")
    figure.update_yaxes(title="Dₑff, м²/с", type="log")
    return _finish(figure, 440)


def thiele_figure(frame: pd.DataFrame) -> go.Figure:
    figure = go.Figure()
    figure.add_trace(go.Scatter(x=frame["phi"], y=frame["eta_analytical"], mode="lines", name="Аналитическое решение"))
    figure.add_trace(go.Scatter(x=frame["phi"], y=frame["eta_fvm_200"], mode="lines", name="FVM, Nr=200"))
    figure.update_xaxes(title="Модуль Тиле φ", type="log")
    figure.update_yaxes(title="Фактор эффективности η", type="log")
    return _finish(figure, 460)


def _finish(figure: go.Figure, height: int) -> go.Figure:
    figure.update_layout(
        height=height, margin=dict(l=25, r=20, t=55, b=35), hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        template="plotly_white",
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font=dict(color="#18212f"),
        hoverlabel=dict(bgcolor="#ffffff", font_color="#18212f", bordercolor="#aab4c3"),
    )
    figure.update_xaxes(
        showgrid=True, gridcolor="#dfe4ea", zerolinecolor="#aab4c3",
        linecolor="#7c8798", tickfont=dict(color="#18212f"), title_font=dict(color="#18212f"),
    )
    figure.update_yaxes(
        showgrid=True, gridcolor="#dfe4ea", zerolinecolor="#aab4c3",
        linecolor="#7c8798", tickfont=dict(color="#18212f"), title_font=dict(color="#18212f"),
    )
    return figure
