import os
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns
import squarify
from matplotlib.colors import TwoSlopeNorm

BASE_DIR = "NHS Hospital Admissions"

FILES = {
    "2020-21": "hosp-epis-stat-admi-diag-2020-21-tab.xlsx",
    "2021-22": "hosp-epis-stat-admi-diag-2021-22-tab.xlsx",
    "2022-23": "hosp-epis-stat-admi-diag-2022-23-tab.xlsx",
    "2023-24": "hosp-epis-stat-admi-diag-2023-24-tab.xlsx",
}

SHEET_NAME = "Primary Diagnosis Summary"
HEADER_ROWS = {
    "2020-21": 9,
    "2021-22": 9,
    "2022-23": 9,
    "2023-24": 0,
}

OUTPUT_DIR = os.path.join(BASE_DIR, "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)


def load_admissions_file(year_label: str, filename: str, header_row: int) -> pd.DataFrame:
    file_path = os.path.join(BASE_DIR, filename)

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    df = pd.read_excel(
        file_path,
        sheet_name=SHEET_NAME,
        header=header_row,
    )

    df.columns = df.columns.astype(str).str.strip()

    normalized_cols = {
        col: " ".join(col.lower().replace("\n", " ").split())
        for col in df.columns
    }
    admissions_candidates = [
        col for col, norm in normalized_cols.items()
        if norm == "admissions" or "finished admission episodes" in norm
    ]
    if not admissions_candidates:
        raise ValueError(f"[{year_label}] Cannot find admissions column in {filename}")

    diagnosis_code_col = df.columns[0]
    diagnosis_desc_col = df.columns[1] if len(df.columns) > 1 else None
    admissions_col = admissions_candidates[0]

    df = df[[diagnosis_code_col, diagnosis_desc_col, admissions_col]].copy()
    df.columns = ["DiagnosisCode", "DiagnosisDesc", year_label]

    df["DiagnosisCode"] = df["DiagnosisCode"].astype(str).str.strip()
    df["DiagnosisDesc"] = df["DiagnosisDesc"].astype(str).str.strip()

    has_desc = (
        df["DiagnosisDesc"].notna()
        & (df["DiagnosisDesc"] != "")
        & (df["DiagnosisDesc"].str.lower() != "nan")
    )
    df["Diagnosis"] = df["DiagnosisCode"]
    df.loc[has_desc, "Diagnosis"] = (
        df.loc[has_desc, "DiagnosisCode"] + " " + df.loc[has_desc, "DiagnosisDesc"]
    )
    df = df[["Diagnosis", year_label]]

    df["Diagnosis"] = df["Diagnosis"].astype(str).str.strip()
    df = df[df["Diagnosis"].notna()]
    df = df[df["Diagnosis"] != ""]
    df = df[df["Diagnosis"].str.lower() != "nan"]
    df = df[df["Diagnosis"].str.lower() != "total"]

    df[year_label] = pd.to_numeric(df[year_label], errors="coerce")
    df = df[df[year_label].notna()]

    if df.empty:
        raise ValueError(f"[{year_label}] Data is empty after cleaning")

    return df


def shorten_label(text: str, max_len: int = 42) -> str:
    if len(text) <= max_len:
        return text
    return text[:max_len - 3] + "..."


# Load and merge data
dataframes = []
for year, filename in FILES.items():
    df_year = load_admissions_file(
        year_label=year,
        filename=filename,
        header_row=HEADER_ROWS[year],
    )
    dataframes.append(df_year)

merged_df = dataframes[0]
for df_next in dataframes[1:]:
    merged_df = pd.merge(merged_df, df_next, on="Diagnosis", how="inner")

if merged_df.empty:
    raise ValueError("Merged dataset is empty. Check diagnosis keys and source layout.")

merged_df = merged_df.groupby("Diagnosis", as_index=False).sum()
merged_df = merged_df.sort_values(by="2023-24", ascending=False).reset_index(drop=True)

# Calculate changes
merged_df["change_20_21_to_21_22"] = merged_df["2021-22"] - merged_df["2020-21"]
merged_df["change_21_22_to_22_23"] = merged_df["2022-23"] - merged_df["2021-22"]
merged_df["change_22_23_to_23_24"] = merged_df["2023-24"] - merged_df["2022-23"]

merged_df["pct_change_20_21_to_21_22"] = (
    merged_df["change_20_21_to_21_22"] / merged_df["2020-21"].replace(0, pd.NA)
) * 100
merged_df["pct_change_21_22_to_22_23"] = (
    merged_df["change_21_22_to_22_23"] / merged_df["2021-22"].replace(0, pd.NA)
) * 100
merged_df["pct_change_22_23_to_23_24"] = (
    merged_df["change_22_23_to_23_24"] / merged_df["2022-23"].replace(0, pd.NA)
) * 100

merged_csv_path = os.path.join(OUTPUT_DIR, "merged_admissions.csv")
merged_df.to_csv(merged_csv_path, index=False, encoding="utf-8-sig")

changes_csv_path = os.path.join(OUTPUT_DIR, "top_changes.csv")
merged_df.to_csv(changes_csv_path, index=False, encoding="utf-8-sig")

report_summary = merged_df[[
    "Diagnosis", "2020-21", "2021-22", "2022-23", "2023-24",
    "change_22_23_to_23_24", "pct_change_22_23_to_23_24"
]].copy()

report_summary_path = os.path.join(OUTPUT_DIR, "report_summary.csv")
report_summary.to_csv(report_summary_path, index=False, encoding="utf-8-sig")

# Heatmap
top_n = 20
plot_df = merged_df.head(top_n).copy()
heatmap_data = plot_df.set_index("Diagnosis")[["2020-21", "2021-22", "2022-23", "2023-24"]]

if heatmap_data.empty:
    raise ValueError("Heatmap input is empty, cannot draw plot.")

plt.figure(figsize=(11, 13))
sns.heatmap(
    heatmap_data,
    annot=True,
    fmt=".0f",
    cmap="YlGnBu",
    linewidths=0.5,
    cbar_kws={"label": "Admissions Volume"}
)

plt.title("Hospital Admissions by Primary Diagnosis Summary (Top 20 Categories)")
plt.xlabel("Year")
plt.ylabel("Diagnosis Category")
plt.tight_layout()

heatmap_path = os.path.join(OUTPUT_DIR, "admissions_heatmap.png")
plt.savefig(heatmap_path, dpi=300, bbox_inches="tight")
plt.close()

# Treemap
treemap_n = 15
treemap_df = merged_df.head(treemap_n).copy()

treemap_df["pct_change_22_23_to_23_24"] = pd.to_numeric(
    treemap_df["pct_change_22_23_to_23_24"], errors="coerce"
).fillna(0)

sizes = treemap_df["2023-24"].tolist()
labels = [
    f"{shorten_label(row['Diagnosis'], 38)}\n{int(row['2023-24']):,}\n{row['pct_change_22_23_to_23_24']:.1f}%"
    for _, row in treemap_df.iterrows()
]

values_for_color = treemap_df["pct_change_22_23_to_23_24"].tolist()

max_abs = max(abs(min(values_for_color)), abs(max(values_for_color))) if values_for_color else 1
norm = TwoSlopeNorm(vmin=-max_abs, vcenter=0, vmax=max_abs)
cmap = plt.get_cmap("RdYlBu")
colors = [cmap(norm(v)) for v in values_for_color]

plt.figure(figsize=(16, 9))
squarify.plot(
    sizes=sizes,
    label=labels,
    color=colors,
    alpha=0.9,
    text_kwargs={"fontsize": 10}
)
plt.axis("off")
plt.title(
    "Treemap of Top 15 Diagnosis Categories in 2023-24\n"
    "Tile Size = Admissions Volume | Tile Color = % Change from 2022-23 to 2023-24"
)

sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
sm.set_array([])
cbar = plt.colorbar(sm, ax=plt.gca(), shrink=0.75, pad=0.01)
cbar.set_label("% Change (2022-23 to 2023-24)")

plt.tight_layout()
treemap_path = os.path.join(OUTPUT_DIR, "admissions_treemap.png")
plt.savefig(treemap_path, dpi=300, bbox_inches="tight")
plt.close()

top_increase = merged_df.sort_values("change_22_23_to_23_24", ascending=False).head(10)
top_decrease = merged_df.sort_values("change_22_23_to_23_24", ascending=True).head(10)

print("\n=== Merged Data Preview ===")
print(merged_df.head())

print("\n=== Top 10 increases from 2022-23 to 2023-24 ===")
print(top_increase[["Diagnosis", "2022-23", "2023-24", "change_22_23_to_23_24"]])

print("\n=== Top 10 decreases from 2022-23 to 2023-24 ===")
print(top_decrease[["Diagnosis", "2022-23", "2023-24", "change_22_23_to_23_24"]])

print("\n=== Output files ===")
print(f"Merged table: {merged_csv_path}")
print(f"Changes table: {changes_csv_path}")
print(f"Report summary: {report_summary_path}")
print(f"Heatmap: {heatmap_path}")
print(f"Treemap: {treemap_path}")