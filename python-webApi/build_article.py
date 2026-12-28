from __future__ import annotations

import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".deps"))

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor
from latex2mathml.converter import convert as latex_to_mathml
from lxml import etree

from rank_results import INTERMEDIATES, metrics


RESULTS = ROOT / "results"
TMP = ROOT / "tmp" / "article"
OUTPUT = ROOT / "output"
MML2OMML_XSL = Path(r"C:\Program Files (x86)\Microsoft Office\root\Office16\MML2OMML.XSL")
MML2OMML = etree.XSLT(etree.parse(str(MML2OMML_XSL)))
TMP.mkdir(parents=True, exist_ok=True)
OUTPUT.mkdir(parents=True, exist_ok=True)


def result(pattern: str) -> Path:
    matches = sorted(RESULTS.glob(pattern))
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one result for {pattern}, found {len(matches)}")
    return matches[0]


BASELINE = result("article_sweep_001_*")
BALANCED = result("R2p00mm_T300C_por0p43503_tau2p0_H2_90pct_*")
all_runs = [path for path in RESULTS.iterdir() if (path / "run_complete.json").exists()]
all_metrics = pd.DataFrame([metrics(path) for path in all_runs])
MAXIMUM = RESULTS / str(all_metrics.loc[all_metrics["conversion"].idxmax(), "name"])


def load_config(directory: Path) -> dict:
    return yaml.safe_load((directory / "normalized_config.yaml").read_text(encoding="utf-8"))


def final_metrics(directory: Path) -> dict[str, float | str]:
    item = metrics(directory)
    item["gradient_total"] = float(item["gradient_C16"])+float(item["gradient_iso"])
    return item


baseline_metrics = final_metrics(BASELINE)
balanced_metrics = final_metrics(BALANCED)
maximum_metrics = final_metrics(MAXIMUM)
baseline_config = load_config(BASELINE)


def center_surface(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    center = frame.loc[frame.groupby("time_s")["cell"].idxmin()].sort_values("time_s")
    surface = frame.loc[frame.groupby("time_s")["cell"].idxmax()].sort_values("time_s")
    return center, surface


def make_figures() -> dict[str, Path]:
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 9, "axes.grid": True,
        "grid.alpha": 0.28, "figure.facecolor": "white", "axes.facecolor": "white",
    })
    figures: dict[str, Path] = {}

    profiles = pd.read_csv(BASELINE / "profiles.csv")
    center, surface = center_surface(profiles)
    fig, axes = plt.subplots(3, 1, figsize=(7.1, 8.0), sharex=True)
    series = [
        ("n-C16H34", "н-C16H34, моль/м³"),
        (None, "Изо-C16, моль/м³"),
        (None, "Продукты крекинга, моль/м³"),
    ]
    for axis, (column, ylabel) in zip(axes, series):
        if column:
            y_center, y_surface = center[column], surface[column]
        elif "Изо" in ylabel:
            y_center = center["mono-iso-C16H34"]+center["multi-iso-C16H34"]
            y_surface = surface["mono-iso-C16H34"]+surface["multi-iso-C16H34"]
        else:
            y_center = center["C2H6-C5H12"]+center["C6H14-C14H30"]
            y_surface = surface["C2H6-C5H12"]+surface["C6H14-C14H30"]
        axis.plot(center["time_s"], y_center, label="внутренняя ячейка", lw=1.8)
        axis.plot(surface["time_s"], y_surface, label="наружная ячейка", lw=1.8)
        axis.set_ylabel(ylabel)
        axis.legend(frameon=False, ncol=2)
    axes[-1].set_xlabel("Время, с")
    fig.tight_layout()
    path = TMP / "baseline_center_surface.png"
    fig.savefig(path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    figures["baseline_center_surface"] = path

    available = profiles["time_s"].drop_duplicates().to_numpy()
    requested = [0.0, 60.0, 600.0, 3600.0]
    chosen = list(dict.fromkeys(float(available[np.argmin(abs(available-time))]) for time in requested))
    fig, axes = plt.subplots(2, 1, figsize=(7.1, 5.7), sharex=True)
    for time in chosen:
        frame = profiles[np.isclose(profiles["time_s"], time)]
        axes[0].plot(frame["r_m"]*1e3, frame["n-C16H34"], label=f"t={time:g} с")
        iso = frame["mono-iso-C16H34"]+frame["multi-iso-C16H34"]
        axes[1].plot(frame["r_m"]*1e3, iso, label=f"t={time:g} с")
    axes[0].set_ylabel("н-C16H34, моль/м³")
    axes[1].set_ylabel("Изо-C16, моль/м³")
    axes[1].set_xlabel("Радиальная координата, мм")
    for axis in axes:
        axis.legend(frameon=False, ncol=2)
    fig.tight_layout()
    path = TMP / "baseline_profiles.png"
    fig.savefig(path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    figures["baseline_profiles"] = path

    first = all_metrics[all_metrics["name"].str.startswith("article_sweep_")].copy()
    temperatures = sorted(first["T_C"].unique())
    radii = sorted(first["R_mm"].unique())
    measures = [
        ("conversion", "Конверсия, %", 100.0),
        ("desired_yield", "Выход целевых изомеров, %", 100.0),
        ("cracking", "Продукты крекинга, %", 100.0),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.6), constrained_layout=True)
    for axis, (column, title, scale) in zip(axes, measures):
        matrix = first.pivot(index="R_mm", columns="T_C", values=column).reindex(index=radii, columns=temperatures)*scale
        image = axis.imshow(matrix, origin="lower", aspect="auto", cmap="viridis")
        axis.set_xticks(range(len(temperatures)), [f"{v:g}" for v in temperatures])
        axis.set_yticks(range(len(radii)), [f"{v:g}" for v in radii])
        axis.set_xlabel("Температура, °C")
        axis.set_ylabel("Радиус, мм")
        axis.set_title(title)
        for row in range(len(radii)):
            for col in range(len(temperatures)):
                value = matrix.iloc[row, col]
                axis.text(col, row, f"{value:.1f}", ha="center", va="center", color="white" if value > matrix.to_numpy().mean() else "black", fontsize=7)
        fig.colorbar(image, ax=axis, shrink=0.76)
    path = TMP / "radius_temperature_sweep.png"
    fig.savefig(path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    figures["radius_temperature_sweep"] = path

    second = all_metrics[all_metrics["name"].str.startswith("R2p00mm_T300C_por")].copy()
    configs = {path.name: load_config(path) for path in all_runs if path.name in set(second["name"])}
    second["porosity"] = [configs[name]["pellet"]["porosity"]["value"] for name in second["name"]]
    second["tortuosity"] = [configs[name]["pellet"]["tortuosity"]["value"] for name in second["name"]]
    second["H2_pct"] = [100.0*configs[name]["bulk"]["mole_fractions"]["C4"] for name in second["name"]]
    fig, axes = plt.subplots(3, 1, figsize=(7.4, 8.3), sharex=True)
    for (porosity, tortuosity), group in second.groupby(["porosity", "tortuosity"]):
        group = group.sort_values("H2_pct")
        label = f"ε={porosity:.3g}, τ={tortuosity:g}"
        axes[0].plot(group["H2_pct"], 100*group["conversion"], marker="o", linewidth=1.8, markersize=4.5, label=label)
        axes[1].plot(group["H2_pct"], 100*group["cracking"], marker="o", linewidth=1.8, markersize=4.5, label=label)
        axes[2].plot(group["H2_pct"], 100*(group["gradient_C16"]+group["gradient_iso"]), marker="o", linewidth=1.8, markersize=4.5, label=label)
    axes[0].set_title("Конверсия")
    axes[1].set_title("Крекинг")
    axes[2].set_title("Радиальный перепад")
    axes[0].set_ylabel("Конверсия, %")
    axes[1].set_ylabel("Крекинг, %")
    axes[2].set_ylabel("Суммарный перепад,\n% C₁₆,₀")
    for axis in axes:
        axis.grid(True, alpha=0.25)
        axis.margins(x=0.03)
    axes[2].set_xlabel("H₂ в исходной смеси, мол.%")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False,
               bbox_to_anchor=(0.5, 0.015), title="Параметры гранулы")
    fig.subplots_adjust(left=0.16, right=0.97, top=0.96, bottom=0.17, hspace=0.40)
    path = TMP / "transport_composition_sweep.png"
    fig.savefig(path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    figures["transport_composition_sweep"] = path

    return figures


def equation_omml(latex: str):
    """Convert LaTeX to an editable native Word equation (OMML)."""
    mathml = latex_to_mathml(latex)
    omml = MML2OMML(etree.fromstring(mathml.encode("utf-8")))
    return parse_xml(etree.tostring(omml, encoding="utf-8"))


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    tc_pr.append(shading)


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    tr_pr.append(repeat)


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    paragraph._p.append(field)


def add_caption(document: Document, label: str, number: int, text: str) -> None:
    paragraph = document.add_paragraph(style="Caption")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(f"{label} {number}. {text}")
    run.font.name = "Times New Roman"
    run.font.size = Pt(10)


def add_figure(document: Document, path: Path, number: int, caption: str, width_cm: float = 16.0) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    paragraph.add_run().add_picture(str(path), width=Cm(width_cm))
    add_caption(document, "Рисунок", number, caption)


def add_equation(document: Document, latex: str, number: int) -> None:
    table = document.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Cm(15.8)
    table.columns[1].width = Cm(1.2)
    left, right = table.rows[0].cells
    left.width, right.width = Cm(15.8), Cm(1.2)
    left.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    right.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    p = left.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_together = True
    p._p.append(equation_omml(latex))
    p = right.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.add_run(f"({number})")
    for cell in (left, right):
        tc_pr = cell._tc.get_or_add_tcPr()
        borders = OxmlElement("w:tcBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            element = OxmlElement(f"w:{edge}")
            element.set(qn("w:val"), "nil")
            borders.append(element)
        tc_pr.append(borders)


def add_table(document: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None) -> None:
    table = document.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    set_repeat_table_header(table.rows[0])
    for index, (cell, text) in enumerate(zip(table.rows[0].cells, headers)):
        cell.text = text
        set_cell_shading(cell, "365F91")
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for run in cell.paragraphs[0].runs:
            run.font.color.rgb = RGBColor(255, 255, 255)
            run.font.bold = True
            run.font.name = "Times New Roman"
            run.font.size = Pt(9)
        if widths:
            cell.width = Cm(widths[index])
    for row_index, values in enumerate(rows):
        cells = table.add_row().cells
        for index, (cell, text) in enumerate(zip(cells, values)):
            cell.text = text
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            if widths:
                cell.width = Cm(widths[index])
            if row_index % 2:
                set_cell_shading(cell, "EAF0F8")
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(0)
                for run in paragraph.runs:
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(9)
    document.add_paragraph()


def add_body(document: Document, text: str, *, bold_lead: str | None = None) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.first_line_indent = Cm(1.0)
    if bold_lead:
        paragraph.add_run(bold_lead).bold = True
    paragraph.add_run(text)


def add_heading(document: Document, text: str, level: int = 1) -> None:
    paragraph = document.add_heading(text, level=level)
    paragraph.paragraph_format.keep_with_next = True


def percent(value: float) -> str:
    return f"{100.0*value:.2f}"


def build_document(figures: dict[str, Path]) -> Path:
    equations = {
        "pde": r"\frac{\partial C_i}{\partial t}=\frac{1}{r}\frac{\partial}{\partial r}\left(rD_{\mathrm{eff},i}\frac{\partial C_i}{\partial r}\right)+\sum_{j=1}^{15}{\nu_{ij}w_j(\mathbf{C},T)}",
        "arrhenius": r"k_{j}^{\pm}(T)=\exp\!\left(\ln k_{0,j}^{\pm}-\frac{E_{j}^{\pm}}{RT}\right)",
        "rate": r"w_j=\frac{C_{\mathrm{ref}}}{60}\left[k_j^+\prod_{i=1}^{15}{y_i^{\alpha_{ij}}}-k_j^-\prod_{i=1}^{15}{y_i^{\beta_{ij}}}\right],\qquad y_i=\frac{C_i}{C_{\mathrm{ref}}}",
        "diff": r"D_{i,L}(T)=D_{i,\mathrm{ref}}\frac{T}{T_{\mathrm{ref}}}\frac{\mu_{\mathrm{ref}}}{\mu(T)},\qquad D_{\mathrm{eff},i}=\frac{\varepsilon_p}{\tau}D_{i,L}(T)",
        "bc": r"\left.\frac{\partial C_i}{\partial r}\right|_{r=0}=0,\qquad C_i(R_p,t)=C_{i,b},\qquad C_i(r,0)=C_{i,0}",
        "fvm": r"\frac{dC_{i,k}}{dt}=\frac{D_{\mathrm{eff},i}}{V_k}\left[A_{k-1}\frac{C_{i,k-1}-C_{i,k}}{\Delta r}+A_k\frac{C_{i,k+1}-C_{i,k}}{\Delta r}\right]+S_i(\mathbf{C}_k)",
        "avg": r"\overline{C}_i(t)=\frac{\sum_{k=1}^{N_r}{V_k C_{i,k}(t)}}{\sum_{k=1}^{N_r}{V_k}},\qquad X_{C16}(t)=1-\frac{\overline{C}_{C16}(t)}{\overline{C}_{C16}(0)}",
    }

    document = Document()
    section = document.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(1.8)

    styles = document.styles
    normal = styles["Normal"]
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.15
    normal.paragraph_format.space_after = Pt(6)
    for style_name, size in (("Title", 18), ("Heading 1", 15), ("Heading 2", 13), ("Caption", 10)):
        style = styles[style_name]
        style.font.name = "Times New Roman"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
    for border in styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")

    header = section.header.paragraphs[0]
    header.text = "Реакционно-диффузионная модель гидроизомеризации н-гексадекана"
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in header.runs:
        run.font.name = "Times New Roman"
        run.font.size = Pt(9)
        run.font.italic = True
    add_page_number(section.footer.paragraphs[0])

    title = document.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.add_run("МАТЕМАТИЧЕСКОЕ МОДЕЛИРОВАНИЕ ВНУТРЕННЕЙ ДИФФУЗИИ ПРИ ГИДРОИЗОМЕРИЗАЦИИ н-ГЕКСАДЕКАНА НА КАТАЛИЗАТОРЕ Pt/SAPO-11")
    author = document.add_paragraph()
    author.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = author.add_run("[Ф.И.О. автора]")
    run.bold = True
    run.font.highlight_color = 7
    affiliation = document.add_paragraph("[Организация, кафедра, город, e-mail]")
    affiliation.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in affiliation.runs:
        run.font.highlight_color = 7

    abstract = document.add_paragraph()
    abstract.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    abstract.add_run("Аннотация. ").bold = True
    abstract.add_run(
        "Разработана демонстрационная реакционно-диффузионная модель пористой цилиндрической гранулы Pt/SAPO-11 для гидроизомеризации н-гексадекана. "
        "За основу принята детализированная 15-стадийная кинетическая схема К. Ф. Колединой и соавт. Переход от модели идеального смешения к пространственно распределённой постановке выполнен добавлением внутренней жидкофазной молекулярной диффузии. "
        "Уравнения баланса компонентов решены методом конечных объёмов по радиальной координате и методом линий с интегратором CVODE/BDF. Выполнены две серии по 24 вычислительных эксперимента: варьирование температуры и радиуса гранулы, а затем пористости, извилистости и доли водорода. "
        f"Максимальная расчётная средняя конверсия внутри гранулы составила {percent(float(maximum_metrics['conversion']))}% при R=2 мм и T=360 °C, однако сопровождалась крекингом {percent(float(maximum_metrics['cracking']))}%. "
        f"Наиболее сбалансированный из рассмотренных режимов при ограничении крекинга характеризовался конверсией {percent(float(balanced_metrics['conversion']))}% и крекингом {percent(float(balanced_metrics['cracking']))}%. "
        "Полученные значения не являются экспериментально валидированным прогнозом, поскольку исходные кинетические параметры имеют apparent-характер и часть транспортных характеристик оценена по литературным данным."
    )
    keywords = document.add_paragraph()
    keywords.add_run("Ключевые слова: ").bold = True
    keywords.add_run("гидроизомеризация; н-гексадекан; Pt/SAPO-11; внутренняя диффузия; пористая гранула; метод конечных объёмов; CVODE.")

    add_heading(document, "Введение")
    add_body(document,
        "Каталитическая гидроизомеризация нормальных алканов применяется для улучшения низкотемпературных свойств дизельных топлив и базовых масел. Катализатор Pt/SAPO-11 сочетает металлические центры гидрирования-дегидрирования и кислотные центры, на которых протекают перегруппировки и крекинг. Селективность процесса определяется не только кинетикой элементарных стадий, но и доступностью реагентов внутри пористой гранулы.")
    add_body(document,
        "В работе К. Ф. Колединой и соавт. [1] построена детализированная кинетическая модель гидроизомеризации н-гексадекана и идентифицированы apparent-параметры 15 стадий по экспериментальным данным при 300–360 °C. В заключении исходной статьи отдельно обозначена необходимость исследовать переход от кинетической области к диффузионной. Настоящая работа развивает эту постановку: в кинетическую систему вводится радиальный перенос компонентов внутри пористой гранулы.")
    add_body(document,
        "Цель работы — разработать программно воспроизводимую модель совместного протекания реакций и внутренней диффузии, оценить чувствительность расчётных профилей к температуре, размеру гранулы и транспортным параметрам, а также определить диапазоны, в которых рост средней конверсии сопровождается приемлемым уровнем крекинга и радиальной неоднородности.")

    add_heading(document, "Исходные данные и принятые допущения")
    add_heading(document, "Экспериментальная и кинетическая основа", 2)
    add_body(document,
        "В качестве референса использована опубликованная модель гидроизомеризации н-гексадекана на Pt/SAPO-11 [1]. В исходных экспериментах давление составляло 3 МПа, температура изменялась от 300 до 360 °C с шагом 20 °C, а размер частиц катализатора находился в диапазоне 2–4 мм. Указанный диапазон относится к размеру частиц, поэтому базовый радиус 1.5 мм в настоящей модели получен как половина условного эквивалентного диаметра 3 мм и не является прямым измерением геометрии гранулы.")
    add_body(document,
        "Из табл. 1 статьи [1] использованы удельная поверхность BET 260 м²/г, объёмы микро- и мезопор 0.07 и 0.28 см³/г, а также концентрации бренстедовских и льюисовских центров 91 и 31 мкмоль/г. Предэкспоненциальные множители и энергии активации прямых и обратных стадий взяты из детализированной схемы (табл. 4 статьи [1]). Стадия R15 считается необратимой в соответствии со схемой источника.")

    add_caption(document, "Таблица", 1, "Основные параметры базового расчёта и их происхождение")
    add_table(document,
        ["Параметр", "Значение", "Происхождение и статус"],
        [
            ["Температура", "593.15 K (320 °C)", "Один из режимов статьи [1]"],
            ["Давление", "3.0 МПа", "Экспериментальное условие [1]"],
            ["Эквивалентный радиус", "1.5 мм", "Оценка из диапазона частиц 2–4 мм [1]"],
            ["Удельная поверхность BET", "260 м²/г", "Таблица 1 статьи [1]"],
            ["Объём микро-/мезопор", "0.07/0.28 см³/г", "Таблица 1 статьи [1]"],
            ["Пористость гранулы", "0.435", "Расчёт из суммарного объёма пор и принятой скелетной плотности"],
            ["Извилистость", "3.0", "Демонстрационная оценка; прямые данные отсутствуют"],
            ["Эффективный радиус пор", "2.69 нм", "Оценка 2Vₚ/SBET, не распределение пор"],
            ["Исходные доли C16/H₂", "0.07/0.93", "Перенос нормировки apparent-модели; не VLE"],
            ["Радиальная сетка", "100 ячеек", "Численный параметр V1"],
            ["Интервал моделирования", "0–3600 с", "Условное соответствие 60 мин из статьи"],
        ], [4.1, 3.5, 9.0])

    add_heading(document, "Выбор модели диффузии", 2)
    add_body(document,
        "Кнудсеновская диффузия описывает столкновения молекул газа со стенками пор и применима прежде всего к газовой фазе при длине свободного пробега, сопоставимой с размером пор. В статье [1] реактор питается газожидкостной смесью при 3 МПа. При таком давлении сравнение температуры только с нормальной температурой кипения недостаточно: давление повышает температуру фазового перехода, а тяжёлый углеводород образует плотную углеводородную фазу. Поэтому для V1 принято, что транспорт внутри гранулы определяется молекулярной диффузией в порах, заполненных жидкой углеводородной фазой.")
    add_body(document,
        "Коэффициент диффузии H₂ в жидком н-гексадекане принят по измерениям Matthews, Rodden и Akgerman [2]. Для углеводородных lump-компонентов использованы оценки на основе высокотемпературной диффузии н-алканов [2, 3]. Температурная зависимость вязкости н-гексадекана при давлениях около 3 МПа взята из данных Sanchez-Vicente и соавт. [4]. Растворимость H₂, фазовое равновесие, частичное заполнение пор и конфигурационная диффузия в каналах SAPO-11 в V1 отдельно не рассчитываются.")

    add_heading(document, "Математическая модель")
    add_heading(document, "Совместное уравнение реакции и диффузии", 2)
    add_body(document,
        "Гранула представлена длинным цилиндром радиуса Rp, а изменение концентраций рассматривается только по радиальной координате. Для каждого из 15 компонентов локальный нестационарный баланс имеет вид")
    add_equation(document, equations["pde"], 1)
    add_body(document,
        "где Ci — концентрация i-го компонента; Deff,i — эффективный коэффициент диффузии; νij — элемент стехиометрической матрицы; wj — скорость j-й реакции. Таким образом, итоговая концентрация определяется одновременно диффузионным членом и суммой локальных химических источников и стоков.")

    add_heading(document, "Кинетический блок", 2)
    add_body(document,
        "Температурная зависимость констант прямых и обратных реакций задаётся уравнением Аррениуса в форме, соответствующей опубликованным логарифмам предэкспоненциальных множителей:")
    add_equation(document, equations["arrhenius"], 2)
    add_body(document,
        "Локальные концентрации нормируются на условную референтную концентрацию Cref=P/(RT), после чего скорости переносятся из исходной минутной шкалы в SI:")
    add_equation(document, equations["rate"], 3)
    add_body(document,
        "Показатели αij и βij определяются детализированной схемой [1]. Для необратимых стадий обратный член отсутствует. Активность кислотных центров в V1 принята постоянной и равной единице; это программное допущение, а не утверждение о физической концентрации протонов.")

    add_heading(document, "Транспортный блок", 2)
    add_body(document,
        "Объёмный коэффициент жидкофазной диффузии масштабируется по температуре и вязкости, а переход к эффективному коэффициенту гранулы выполняется через пористость εp и извилистость τ:")
    add_equation(document, equations["diff"], 4)
    add_body(document,
        "На оси цилиндра задаётся условие симметрии, а на внешней поверхности — фиксированная bulk-концентрация:")
    add_equation(document, equations["bc"], 5)
    add_body(document,
        "Условие Дирихле на поверхности исключает внешнюю плёнку массопереноса и динамику состава реакционной среды. Поэтому рассчитанное истощение внутри гранулы нельзя напрямую отождествлять с конверсией на выходе проточного реактора.")

    add_heading(document, "Численная реализация", 2)
    add_body(document,
        "Радиальная область разбита на кольцевые контрольные объёмы. Для внутренней ячейки поток через ось равен нулю; для наружной ячейки используется половинное расстояние до заданной поверхностной концентрации. Полудискретное уравнение для контрольного объёма k имеет вид")
    add_equation(document, equations["fvm"], 6)
    add_body(document,
        "После пространственной дискретизации получается жёсткая система обыкновенных дифференциальных уравнений. Интегрирование выполняется CVODE методом BDF с адаптивным внутренним шагом. Концентрации не обрезаются операцией max(C,0); существенные отрицательные значения считаются ошибкой решателя. Средняя концентрация и расчётная конверсия определяются формулами")
    add_equation(document, equations["avg"], 7)
    add_body(document,
        "Величина XC16 характеризует среднее истощение н-C16 внутри гранулы при фиксированной внешней границе. Это локальный показатель модели гранулы, а не экспериментальная реакторная конверсия.")

    add_heading(document, "Результаты и обсуждение")
    add_heading(document, "Базовый расчёт по параметрам статьи", 2)
    add_body(document,
        f"Для базового режима T=320 °C, P=3 МПа и Rp=1.5 мм средняя расчётная конверсия внутри гранулы к 3600 с составила {percent(float(baseline_metrics['conversion']))}%. Выход моно- и мультиразветвлённых изомеров составил {percent(float(baseline_metrics['desired_yield']))}% от начальной концентрации н-C16, доля стабильных продуктов крекинга — {percent(float(baseline_metrics['cracking']))}%. Значительные различия между внутренней и наружной ячейками свидетельствуют о пространственной неоднородности, однако для продуктов она дополнительно усиливается нулевой bulk-концентрацией на границе.")
    add_figure(document, figures["baseline_center_surface"], 1,
        "Изменение концентраций во внутренней и наружной ячейках базовой гранулы при 320 °C и радиусе 1.5 мм.")
    add_figure(document, figures["baseline_profiles"], 2,
        "Радиальные профили н-C16H34 и суммарных изо-C16 в выбранные моменты времени базового расчёта.")

    add_heading(document, "Влияние температуры и радиуса", 2)
    add_body(document,
        "В первой серии выполнено 24 расчёта: шесть радиусов от 0.25 до 2.0 мм и четыре температуры 300, 320, 340 и 360 °C. Повышение температуры и радиуса увеличивало среднее истощение н-C16 внутри гранулы. Одновременно при 340–360 °C резко возрастала доля продуктов крекинга, что согласуется с выводом статьи [1] о повышенной температурной чувствительности крекинговых стадий.")
    add_figure(document, figures["radius_temperature_sweep"], 3,
        "Расчётная конверсия, выход целевых изомеров и образование стабильных продуктов крекинга в серии радиус–температура.", 17.0)
    add_body(document,
        f"Максимальная средняя конверсия {percent(float(maximum_metrics['conversion']))}% получена при Rp={float(maximum_metrics['R_mm']):g} мм и T={float(maximum_metrics['T_C']):g} °C. Однако этому режиму соответствовали крекинг {percent(float(maximum_metrics['cracking']))}% и наиболее выраженные радиальные градиенты. Поэтому данный случай является максимумом выбранного показателя, но не оптимальным селективным режимом.")

    add_heading(document, "Влияние пористости, извилистости и состава", 2)
    add_body(document,
        "Во второй серии при фиксированных Rp=2 мм и T=300 °C исследованы три значения пористости, два значения извилистости и четыре доли водорода; всего 24 комбинации. Транспорт определяется прежде всего отношением εp/τ. Уменьшение извилистости повышало эффективную диффузию и снижало радиальную неоднородность, тогда как изменение состава H₂/C16 в исследованном диапазоне влияло на показатели слабее, чем структурные параметры.")
    add_figure(document, figures["transport_composition_sweep"], 4,
        "Влияние доли водорода и отношения пористости к извилистости на конверсию, крекинг и радиальные перепады.", 17.0)

    add_caption(document, "Таблица", 2, "Сравнение характерных расчётных режимов")
    add_table(document,
        ["Режим", "X C16, %", "Изо-C16, %", "Крекинг, %", "ΔC16 центр–поверхность, % C₁,₀"],
        [
            ["Параметры статьи: R=1.5 мм, 320 °C", percent(float(baseline_metrics["conversion"])), percent(float(baseline_metrics["desired_yield"])), percent(float(baseline_metrics["cracking"])), percent(float(baseline_metrics["gradient_C16"]))],
            ["Максимальная конверсия: R=2 мм, 360 °C", percent(float(maximum_metrics["conversion"])), percent(float(maximum_metrics["desired_yield"])), percent(float(maximum_metrics["cracking"])), percent(float(maximum_metrics["gradient_C16"]))],
            ["Компромисс: R=2 мм, 300 °C, ε=0.435, τ=2, H₂=90%", percent(float(balanced_metrics["conversion"])), percent(float(balanced_metrics["desired_yield"])), percent(float(balanced_metrics["cracking"])), percent(float(balanced_metrics["gradient_C16"]))],
        ], [5.8, 2.1, 2.3, 2.1, 4.0])

    add_heading(document, "Ограничения и корректная интерпретация")
    limitations = [
        "Кинетические параметры [1] являются apparent-параметрами, идентифицированными без явного отделения внутреннего переноса. Их совместное использование с явной диффузией может повторно учитывать часть транспортного сопротивления.",
        "Исходные переменные статьи — мольные доли и условное время контакта. Переход к концентрациям через Cref=P/(RT) и соответствие 1 мин → 60 с являются демонстрационным вложением, а не экспериментально установленным преобразованием.",
        "Модель содержит только внутренний радиальный перенос. Внешняя плёнка, проточный реактор, изменение bulk-состава, тепловые эффекты и падение давления не рассматриваются.",
        "Жидкофазное заполнение пор принято как рабочая гипотеза. Не рассчитаны газожидкостное равновесие, растворимость H₂ и степень насыщения пор.",
        "Гранула заменена длинным цилиндром, хотя точные радиус и длина частиц не опубликованы. При эквивалентной длине 3 мм условие длинного цилиндра не выполняется.",
        "Коэффициенты диффузии большинства lump-компонентов и извилистость оценены; конфигурационная диффузия в одномерных каналах SAPO-11 отсутствует.",
        "Малые значения численного фактора эффективности отдельных обратимых стадий нельзя трактовать как прямую долю потери активности: чистая скорость может быть мала из-за компенсации прямого и обратного потоков.",
    ]
    for item in limitations:
        paragraph = document.add_paragraph(style="List Bullet")
        paragraph.add_run(item)
    add_body(document,
        "Следовательно, результаты следует рассматривать как проверку архитектуры программного комплекса и качественное исследование чувствительности. Для научной валидации необходимы intrinsic-кинетические параметры, независимые данные по диффузии и геометрии гранул, а также экспериментальная проверка на условиях, не использованных при идентификации кинетики.")

    add_heading(document, "Заключение")
    conclusions = [
        "Разработана V1-модель пористой цилиндрической гранулы Pt/SAPO-11, объединяющая детализированную 15-стадийную кинетику и внутреннюю жидкофазную диффузию.",
        "Получено итоговое уравнение концентраций в форме нестационарного реакционно-диффузионного баланса; численное решение реализовано методом конечных объёмов и CVODE/BDF.",
        f"При исходных параметрах статьи расчётная средняя конверсия внутри гранулы составила {percent(float(baseline_metrics['conversion']))}%, а крекинг — {percent(float(baseline_metrics['cracking']))}%.",
        f"Наибольшая конверсия {percent(float(maximum_metrics['conversion']))}% получена для варианта гранулы радиусом 2 мм при 360 °C. Химически это тот же Pt/SAPO-11; менялись размер и режим. Высокая конверсия сопровождалась крекингом {percent(float(maximum_metrics['cracking']))}%, поэтому этот вариант нельзя считать лучшим по совокупности критериев.",
        f"В качестве компромисса среди исследованных случаев выделен режим R=2 мм, T=300 °C, ε=0.435, τ=2 и H₂=90 мол.%: конверсия {percent(float(balanced_metrics['conversion']))}%, крекинг {percent(float(balanced_metrics['cracking']))}%. При этом внутренние градиенты остаются заметными.",
        "Количественные результаты не являются окончательным прогнозом до повторной идентификации intrinsic-кинетики и экспериментальной валидации реакционно-диффузионной модели.",
    ]
    for item in conclusions:
        paragraph = document.add_paragraph(style="List Number")
        paragraph.add_run(item)

    add_heading(document, "Список литературы")
    references = [
        "Коледина К. Ф., Малунов А. И., Зайнуллин Р. З., Аглиуллин М. Р., Губайдуллин И. М., Коледин С. Н. Кинетика и механизм каталитической гидроизомеризации н-гексадекана на катализаторе Pt/SAPO-11 // Журнал физической химии. 2026. Т. 100. № 1. С. 76–86. DOI: 10.7868/S3034553726010086.",
        "Matthews M. A., Rodden J. B., Akgerman A. High-temperature diffusion of hydrogen, carbon monoxide, and carbon dioxide in liquid n-heptane, n-dodecane, and n-hexadecane // Journal of Chemical & Engineering Data. 1987. Vol. 32. P. 319–322. DOI: 10.1021/je00049a012.",
        "Matthews M. A., Akgerman A. Diffusion coefficients for binary alkane mixtures to 573 K and 3.5 MPa // AIChE Journal. 1987. Vol. 33. P. 881–885. DOI: 10.1002/aic.690330602.",
        "Sanchez-Vicente Y. et al. Viscosities of liquid hexadecane at temperatures between 323 K and 673 K and pressures up to 4 MPa // Journal of Chemical & Engineering Data. 2019. Vol. 64. P. 706–712. DOI: 10.1021/acs.jced.8b00930.",
        "Hindmarsh A. C. et al. SUNDIALS: Suite of nonlinear and differential/algebraic equation solvers // ACM Transactions on Mathematical Software. 2005. Vol. 31. P. 363–396. DOI: 10.1145/1089014.1089020.",
    ]
    for index, reference in enumerate(references, 1):
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(0.7)
        paragraph.paragraph_format.first_line_indent = Cm(-0.7)
        paragraph.add_run(f"{index}. {reference}")

    add_heading(document, "Сведения для доработки рукописи")
    paragraph = document.add_paragraph()
    run = paragraph.add_run(
        "Перед подачей необходимо заполнить сведения об авторе и организации, согласовать название, формат ссылок и терминологию с научным руководителем, а также заменить демонстрационные оценки измеренными параметрами по мере их появления."
    )
    run.font.highlight_color = 7

    output = OUTPUT / os.environ.get("ARTICLE_OUTPUT_NAME", "article_hydroisomerization_v1.docx")
    document.save(output)
    return output


if __name__ == "__main__":
    figures = make_figures()
    path = build_document(figures)
    print(path)
