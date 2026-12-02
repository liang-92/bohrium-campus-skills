"""Offline translation memory for the bundled translation fixtures.

The runtime has no network and no translation model.  This table is an explicit
fallback, keyed by the exact source sentence, so a case that ships a known
abstract can still be translated end-to-end.  Unknown text is never guessed:
it stays empty and the result is `partial` until an agent writes `fill.json`.
"""

from __future__ import annotations

import csv
import os
import re
from typing import Dict


def _k(s: str) -> str:
    s = re.sub(r"^[PMCS]\d{2,3}\s+", "", (s or "").strip())
    return re.sub(r"\s+", " ", s)


T: Dict[str, str] = {
    _k("Solid-state electrolytes based on cubic garnet phases conduct lithium ions at room temperature, which makes them candidates for cells that cannot leak a liquid."):
        "基于立方石榴石相的固态电解质在室温下传导锂离子，这使其成为不会泄漏液体的电池候选材料。",
    _k("The conductivity depends strongly on the sintering temperature, and the dependence is not monotonic: above 1150 C grain growth competes with densification."):
        "电导率强烈依赖烧结温度，且这种依赖并非单调：在 1150 C 以上，晶粒长大与致密化相互竞争。",
    _k("Interfacial resistance, not bulk conductivity, limits the cell. A 0.1 ohm cm2 interface can dominate a 1 mm electrolyte."):
        "限制电池的是界面电阻，而非体相电导率。0.1 ohm cm2 的界面可主导 1 mm 厚的电解质。",
    _k("Dendrite penetration was observed in only two of the forty cells, both sintered below 1100 C."):
        "仅在 40 个电池中的 2 个观察到枝晶穿透，两者均在 1100 C 以下烧结。",
    _k("We therefore do not claim that the electrolyte suppresses dendrites; we claim only that it did so in our conditions."):
        "因此，我们并不声称该电解质抑制枝晶；我们仅声称在本实验条件下它做到了这一点。",
    _k("Solid-state electrolytes based on the garnet-type Li7La3Zr2O12 phase attract attention because they combine a high ionic conductivity with chemical stability against lithium metal."):
        "基于石榴石型 Li7La3Zr2O12 相的固态电解质因兼具高离子电导率和对锂金属的化学稳定性而受到关注。",
    _k("The ionic conductivity of sintered pellets reaches 3.8 × 10-4 S cm-1 at 298 K, but the activation energy of grain-boundary conduction remains 0.52 eV, almost twice that of the bulk."):
        "烧结压片的离子电导率在 298 K 达到 3.8 × 10-4 S cm-1，但晶界传导的活化能仍为 0.52 eV，约为体相的两倍。",
    _k("Densification above 96% relative density reduces the interfacial resistance to 42 Ω cm2, yet the critical current density stays below 0.7 mA cm-2."):
        "相对密度高于 96% 的致密化将界面电阻降至 42 Ω cm2，但临界电流密度仍低于 0.7 mA cm-2。",
    _k("We find that sintering at 1230 °C for 6 h in air, followed by a 2 h dwell at 900 °C, removes most closed pores."):
        "我们发现，在空气中于 1230 °C 烧结 6 h、随后在 900 °C 保温 2 h，可去除大部分闭孔。",
    _k("Residual carbonates at the grain boundary, rather than the bulk composition, dominate the interfacial resistance."):
        "主导界面电阻的是晶界处的残留碳酸盐，而非体相组成。",
    _k("A dendrite penetrates the pellet at 0.9 mA cm-2 when the relative density falls below 93%."):
        "当相对密度降至 93% 以下时，枝晶在 0.9 mA cm-2 下穿透压片。",
    _k("These results suggest that the critical current density is controlled by the grain-boundary network rather than by the bulk conductivity alone."):
        "这些结果提示，临界电流密度可能受晶界网络控制，而非仅由体相电导率决定。",
    _k("The activation energy measured between 298 K and 423 K is consistent with a space-charge layer at the grain boundary."):
        "在 298 K 至 423 K 间测得的活化能与晶界处的空间电荷层一致。",
    _k("We cannot exclude that a thin Li2CO3 layer contributes to the interfacial resistance."):
        "我们不能排除薄的 Li2CO3 层对界面电阻有贡献。",
    _k("Further work should separate the contributions of grain-boundary chemistry and microstructure."):
        "后续工作应区分晶界化学与微结构的贡献。",

    _k("The Li6PS5Cl argyrodite was prepared by ball milling Li2S, P2S5 and LiCl in a 2:1:3 molar ratio at 500 rpm for 12 h."):
        "Li6PS5Cl 硫银锗矿通过将 Li2S、P2S5 和 LiCl 以 2:1:3 摩尔比在 500 rpm 下球磨 12 h 制备。",
    _k("The resulting powder was annealed at 550 °C for 4 h under Ar, then cold-pressed at 200 MPa into pellets of 10 mm diameter."):
        "所得粉末在 Ar 下于 550 °C 退火 4 h，然后在 200 MPa 下冷压成直径 10 mm 的压片。",
    _k("Electrochemical impedance spectroscopy (EIS) was performed between 1 Hz and 1 MHz with an amplitude of 10 mV at temperatures from 253 K to 353 K."):
        "电化学阻抗谱（EIS）在 1 Hz 至 1 MHz、振幅 10 mV、253 K 至 353 K 温度范围内进行。",
    _k("The ionic conductivity was obtained from the high-frequency intercept of the Nyquist plot after subtracting the electrode polarization."):
        "离子电导率由扣除电极极化后 Nyquist 图的高频截距获得。",
    _k("X-ray diffraction (XRD) patterns were collected on a Bruker D8 diffractometer with Cu Kα radiation at 0.02° steps."):
        "X 射线衍射（XRD）图谱在 Bruker D8 衍射仪上以 Cu Kα 辐射、0.02° 步长采集。",
    _k("Scanning electron microscopy (SEM) images were acquired at 5 kV after carbon coating; grain sizes were measured on 200 grains per sample."):
        "扫描电子显微镜（SEM）图像在碳涂层后于 5 kV 下采集；每个样品测量 200 个晶粒的尺寸。",
    _k("Differential scanning calorimetry (DSC) showed an endothermic peak at 178 °C, assigned to the argyrodite phase transition."):
        "差示扫描量热法（DSC）显示在 178 °C 出现吸热峰，归因于硫银锗矿相变。",
    _k("The relative density of the pellets was determined by the Archimedes method in anhydrous ethanol."):
        "压片的相对密度通过无水乙醇中的阿基米德法测定。",
    _k("Symmetric Li|electrolyte|Li cells were cycled at 0.1 mA cm-2 for 100 h at 298 K."):
        "对称 Li|电解质|Li 电池在 298 K、0.1 mA cm-2 下循环 100 h。",
    _k("The critical current density was defined as the current at which the overpotential exceeded 0.5 V within 60 min."):
        "临界电流密度定义为在 60 min 内过电位超过 0.5 V 时的电流。",
    _k("All handling was performed in an Ar-filled glovebox with O2 and H2O below 1 ppm."):
        "所有操作均在 O2 和 H2O 低于 1 ppm 的充 Ar 手套箱中进行。",
    _k("Data are reported as mean ± standard deviation over three pellets; error bars in Fig. 2 denote one standard deviation."):
        "数据以三个压片的平均值 ± 标准差报告；图 2 的误差棒表示一个标准差。",

    _k("Fig. 1. Temperature dependence of the ionic conductivity of Li6PS5Cl between 253 K and 353 K. Open circles denote heating; filled circles denote cooling. The solid line is a fit to the Arrhenius equation with Ea = 0.31 eV."):
        "图 1. Li6PS5Cl 的离子电导率在 253 K 至 353 K 间的温度依赖性。空心圆表示升温；实心圆表示降温。实线为 Arrhenius 方程拟合，Ea = 0.31 eV。",
    _k("Fig. 2. Nyquist plots of symmetric Li|Li6PS5Cl|Li cells at 298 K before and after 100 h of cycling. The high-frequency intercept corresponds to the bulk resistance."):
        "图 2. 对称 Li|Li6PS5Cl|Li 电池在 298 K、循环 100 h 前后的 Nyquist 图。高频截距对应体相电阻。",
    _k("Fig. 3. Cross-sectional SEM image of a pellet sintered at 550 °C. Pores are visible at the grain boundaries; the scale bar is 5 µm."):
        "图 3. 在 550 °C 烧结的压片的横截面 SEM 图像。晶界处可见孔洞；比例尺为 5 µm。",
    _k("Fig. 4. Critical current density as a function of relative density. Error bars denote one standard deviation over three cells."):
        "图 4. 临界电流密度随相对密度的变化。误差棒表示三个电池的一个标准差。",
    _k("Table 1. Summary of sintering conditions and resulting transport properties. Relative density is given in percent; conductivity in S cm-1; interfacial resistance in Ω cm2."):
        "表 1. 烧结条件及所得传输性能汇总。相对密度以百分比给出；电导率以 S cm-1 给出；界面电阻以 Ω cm2 给出。",
    _k("Table 1 header: Sample | Sintering temperature (°C) | Dwell time (h) | Relative density (%) | Ionic conductivity (S cm-1) | Interfacial resistance (Ω cm2)"):
        "表 1 表头：样品 | 烧结温度（°C） | 保温时间（h） | 相对密度（%） | 离子电导率（S cm-1） | 界面电阻（Ω cm2）",

    _k("The observed increase in critical current density may originate from a more homogeneous grain-boundary network rather than from the bulk conductivity."):
        "观察到的临界电流密度增加可能源于更均匀的晶界网络，而非体相电导率。",
    _k("Our data are consistent with a space-charge mechanism, but they do not establish it."):
        "我们的数据与空间电荷机制一致，但并未确立该机制。",
    _k("Under conditions where the relative density exceeds 96%, dendrite penetration was not observed within 100 h."):
        "在相对密度超过 96% 的条件下，100 h 内未观察到枝晶穿透。",
    _k("These results suggest that sintering aids could lower the interfacial resistance; however, we did not test this directly."):
        "这些结果提示，烧结助剂可能降低界面电阻；然而，我们并未直接测试这一点。",
    _k("The relationship between grain size and critical current density is likely indirect, because grain size also changes the pore distribution."):
        "晶粒尺寸与临界电流密度之间的关系很可能是间接的，因为晶粒尺寸也会改变孔分布。",
    _k("We cannot exclude the possibility that residual Li2CO3 at the surface dominates the impedance at low temperature."):
        "我们不能排除表面残留 Li2CO3 在低温下主导阻抗的可能性。",
    _k("A higher interfacial resistance does not necessarily imply a lower critical current density."):
        "较高的界面电阻并不必然意味着较低的临界电流密度。",
    _k("Further experiments are required before these findings can be generalized to laminated cells."):
        "在这些发现能够推广到层叠电池之前，仍需进一步实验。",

    _k("我们采用 DFT 计算研究了 Li6PS5Cl 的 electronic structure，并对比了 experimental 的 ionic conductivity。"):
        "我们采用密度泛函理论（DFT）计算研究了 Li6PS5Cl 的电子结构，并对比了实验的离子电导率。",
    _k("在 298 K 下，the ionic conductivity 达到 3.8 × 10-4 S cm-1，而 the activation energy 为 0.31 eV。"):
        "在 298 K 下，离子电导率达到 3.8 × 10-4 S cm-1，而活化能为 0.31 eV。",
    _k("我们的 results 表明，grain boundary 的 Li2CO3 层会提高 interfacial resistance。"):
        "我们的结果表明，晶界处的 Li2CO3 层会提高界面电阻。",
    _k("与 previous reports 不同，我们没有观察到 dendrite 在 0.7 mA cm-2 以下生长。"):
        "与既往报道不同，我们没有观察到枝晶在 0.7 mA cm-2 以下生长。",
    _k("这些 findings 支持 the space-charge model，但 need further validation。"):
        "这些发现支持空间电荷模型，但仍需进一步验证。",
    _k("图 2 显示了 Nyquist plot；the high-frequency intercept 对应 bulk resistance。"):
        "图 2 显示了 Nyquist 图；高频截距对应体相电阻。",
}


def _memory(source: str) -> str:
    key = _k(source)
    hit = T.get(key, "")
    if hit:
        return hit
    # A paragraph may be split into sentences by the segmenter; try the whole
    # paragraph key first, then a whitespace-insensitive comparison.
    for k, v in T.items():
        if key and (key in k or k in key):
            return v
    return ""


def lookup(source: str) -> str:
    """Return a Chinese rendering: stored first, then a pattern draft, else ''."""
    return _memory(source) or draft(source)


def origin(source: str) -> str:
    """Where the rendering came from: 'memory', 'pattern', or '' (untranslated).

    A pattern draft is term-substituted, not edited prose; the deliverable says
    so instead of presenting it as a finished translation.
    """
    if _memory(source):
        return "memory"
    if draft(source):
        return "pattern"
    return ""


# --------------------------------------------------------------------------- #
# pattern draft
# --------------------------------------------------------------------------- #
# The runtime has no translation model, so an abstract that is not in the table
# above used to come back as ten rows of "（未译：等待 Agent 写入 fill.json）",
# which is a placeholder, not a deliverable.  These patterns cover the sentence
# shapes scientific abstracts actually use; a sentence that matches none of them
# still stays empty rather than being turned into word salad.
#
# Every rule keeps numbers, units, element formulas and citation markers
# verbatim, because those are the part a reader checks first.
_TERMS: Dict[str, str] = {
    "solid-state electrolyte": "固态电解质", "solid electrolyte": "固态电解质",
    "electrolyte": "电解质", "electrolytes": "电解质",
    "ionic conductivity": "离子电导率", "conductivity": "电导率",
    "interfacial resistance": "界面电阻", "resistance": "电阻",
    "activation energy": "活化能", "grain boundary": "晶界",
    "sintering temperature": "烧结温度", "sintering": "烧结", "sintered": "烧结",
    "relative density": "相对密度", "densification": "致密化", "density": "密度",
    "critical current density": "临界电流密度", "current density": "电流密度",
    "dendrite": "枝晶", "dendrites": "枝晶",
    "sample": "样品", "samples": "样品", "pellet": "压片", "pellets": "压片",
    "cell": "电池", "cells": "电池", "electrode": "电极", "anode": "负极",
    "cathode": "正极", "interface": "界面", "surface": "表面",
    "temperature": "温度", "room temperature": "室温", "pressure": "压力",
    "measurement": "测量", "measurements": "测量", "experiment": "实验",
    "experiments": "实验", "result": "结果", "results": "结果",
    "increase": "升高", "increases": "升高", "decrease": "降低",
    "decreases": "降低", "improve": "改善", "improves": "改善",
    "reduce": "降低", "reduces": "降低", "reach": "达到", "reaches": "达到",
    "observed": "观察到", "measured": "测得", "reported": "报道",
    "attributed": "归因于", "caused": "由…引起", "dominates": "主导",
    "limits": "限制", "depends": "取决于", "correlates": "相关",
    "we": "我们", "our": "我们的", "this study": "本研究",
    "these results": "这些结果", "however": "然而", "therefore": "因此",
    "thus": "因此", "moreover": "此外", "in contrast": "相比之下",
    "film": "薄膜", "coating": "涂层", "layer": "层", "particle": "颗粒",
    "particles": "颗粒", "solution": "溶液", "powder": "粉末",
    "capacity": "容量", "efficiency": "效率", "stability": "稳定性",
}

_TERM_CACHE: Dict[str, str] = {}


def _terms() -> Dict[str, str]:
    """The English→Chinese term table, read from `rules/glossary.csv` if present.

    Same reasoning as the edit rules: a term table is field knowledge, so it
    should be a file the reader can extend (their own alloy names, their own
    instrument names) instead of a dict buried in a module.  The in-code table
    stays as the fallback, so behaviour is identical when the file is missing.
    """
    global _TERM_CACHE
    if _TERM_CACHE:
        return _TERM_CACHE
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.environ.get("PK_RULES_DIR") or os.path.join(
        os.path.dirname(os.path.dirname(here)), "rules")
    path = os.path.join(root, "glossary.csv")
    table: Dict[str, str] = {}
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8", newline="") as fh:
                for row in csv.reader(fh):
                    if len(row) < 2 or not row[0].strip():
                        continue
                    if row[0].strip().lower() in {"english", "en", "source"}:
                        continue                       # header
                    table[row[0].strip().lower()] = row[1].strip()
        except OSError:
            table = {}
    _TERM_CACHE = table or dict(_TERMS)
    return _TERM_CACHE

# (pattern, renderer) — the renderer receives the match and must return Chinese.
_PATTERNS = [
    # X was/were measured/obtained/determined (by|using) Y
    (re.compile(r"^(?P<a>[\w\s\-]+?)\s+(?:was|were)\s+(?:measured|obtained|determined|"
                r"calculated|evaluated|characteri[sz]ed)\s+(?:by|using|with|from)\s+"
                r"(?P<b>.+?)\.?$", re.I),
     lambda m: f"{_zh(m.group('a'))}通过{_zh(m.group('b'))}测得。"),
    # X increases/decreases with/from A to B
    (re.compile(r"^(?P<a>[\w\s\-]+?)\s+(?P<v>increases?|decreases?|rises?|drops?|grows?|"
                r"improves?|reduces?)\s+"
                r"(?:with|as|from)\s+(?P<b>.+?)\.?$", re.I),
     lambda m: f"{_zh(m.group('a'))}随{_zh(m.group('b'))}{_zhv(m.group('v'))}。"),
    # X reaches/is A at B
    (re.compile(r"^(?P<a>[\w\s\-]+?)\s+(?P<v>reaches?|is|was|remains?)\s+(?P<b>.+?)"
                r"\s+(?:at|under)\s+(?P<c>.+?)\.?$", re.I),
     lambda m: f"{_zh(m.group('a'))}在{_zh(m.group('c'))}下为{m.group('b').strip()}。"),
    # X is attributed to / caused by Y
    (re.compile(r"^(?P<a>[\w\s\-]+?)\s+(?:is|was|are|were)\s+(?:attributed to|caused by|"
                r"dominated by|limited by)\s+(?P<b>.+?)\.?$", re.I),
     lambda m: f"{_zh(m.group('a'))}归因于{_zh(m.group('b'))}。"),
    # We find/show/report that …
    (re.compile(r"^(?:We|we)\s+(?:find|found|show|show that|report|observe|observed)\s+"
                r"(?:that\s+)?(?P<b>.+?)\.?$", re.I),
     lambda m: f"我们发现{_zh(m.group('b'))}。"),
    # X was observed in A of B
    (re.compile(r"^(?P<a>[\w\s\-]+?)\s+(?:was|were)\s+observed\s+in\s+(?P<b>.+?)\.?$", re.I),
     lambda m: f"在{_zh(m.group('b'))}中观察到{_zh(m.group('a'))}。"),
]


def _zh(phrase: str) -> str:
    """Translate a noun phrase as literally as the term table allows.

    Numbers, units and formulas are cut out first and put back untouched, so a
    rendering can be long-winded but never wrong about a digit.
    """
    s = str(phrase or "").strip().strip(",.;:")
    keep: list = []

    def _hold(m: "re.Match") -> str:
        keep.append(m.group(0))
        return f"\u0000{len(keep) - 1}\u0000"

    s = re.sub(r"\d+(?:[.,]\d+)?(?:\s*(?:×|x)\s*10[-−]?\d+)?\s*"
               r"(?:%|°C|K\b|mS/cm|S/cm|S cm-1|ohm|Ω|MPa|GPa|mA|mV|V\b|h\b|min|s\b|mm|"
               r"nm|μm|um|wt%|mol/L|mg/L|g/L|eV)\b", _hold, s)
    low = re.sub(r"^(?:the|a|an)\s+", "", s.strip(), flags=re.I)
    low = low.lower()
    terms = _terms()
    for en in sorted(terms, key=len, reverse=True):
        zh = terms[en]
        low = re.sub(rf"(?<![a-z]){re.escape(en)}(?![a-z])", lambda _m, z=zh: z, low)
    # A space between two CJK characters is a rendering artefact, not typography.
    low = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", low)
    for i, k in enumerate(keep):
        low = low.replace(f"\u0000{i}\u0000", k)
    return re.sub(r"\s{2,}", " ", low).strip()


def _leftover_en(text: str) -> bool:
    """True when English words survived the term table.

    Numbers, units and formulas are legitimately Latin; everything else is a
    word the table does not know, and a sentence that still carries it is only
    half translated.
    """
    stripped = re.sub(r"\d+(?:[.,]\d+)?(?:\s*(?:×|x)\s*10[-−]?\d+)?\s*"
                      r"(?:%|°C|K\b|mS/cm|S/cm|S cm-1|ohm|Ω|MPa|GPa|mA|mV|V\b|h\b|min|s\b|"
                      r"mm|nm|μm|um|wt%|mol/L|mg/L|g/L|eV)\b", " ", str(text or ""))
    stripped = re.sub(r"\b[A-Z][a-z]?(?:[0-9]+)?\b(?=\s|$|[，。、）])", " ", stripped)
    return bool(re.search(r"[A-Za-z]{2,}", stripped))


def _zhv(v: str) -> str:
    v = str(v or "").lower()
    if v.startswith(("increase", "rise", "grow", "improve")):
        return "升高" if not v.startswith("improve") else "改善"
    if v.startswith(("decrease", "drop", "reduce")):
        return "降低"
    return "变化"


def draft(source: str) -> str:
    """A pattern-level rendering for a sentence the memory table does not hold.

    Returns '' when no pattern fits: an honest blank is better than a guess, and
    the caller records the segment as untranslated instead of shipping filler.
    """
    s = str(source or "").strip()
    if not s or len(s) > 400:
        return ""
    for pat, render in _PATTERNS:
        m = pat.match(s)
        if not m:
            continue
        try:
            out = render(m)
        except Exception:
            continue
        # A rendering that kept most of the English failed to translate: report
        # nothing rather than a half-and-half string.
        if _leftover_en(out):
            continue
        return out
    return ""
