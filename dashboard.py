from io import BytesIO
import pandas as pd
import streamlit as st

st.set_page_config(page_title="SMT Production Dashboard", layout="wide")

LINES = [f"S{i}" for i in range(1, 21)]


def read_uploaded_file(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    if name.endswith(".csv"):
        return pd.read_csv(uploaded_file)
    xl = pd.ExcelFile(uploaded_file)
    for sheet in xl.sheet_names:
        if "masterlist" in sheet.lower():
            return xl.parse(sheet)
    return xl.parse(xl.sheet_names[0])


def normalize_master(df_master: pd.DataFrame) -> pd.DataFrame:
    if df_master.empty:
        return pd.DataFrame()

    df = df_master.copy()
    fill_cols = [
        c for c in df.columns
        if any(k in str(c).lower() for k in ["customer", "model", "board", "pcb p/n", "pcb rev", "side"])
    ]
    for col in fill_cols:
        df[col] = df[col].ffill()

    smt_col = next((c for c in df.columns if "smt p/n" in str(c).lower()), None)
    fg_col = next((c for c in df.columns if "fg p/n" in str(c).lower()), None)
    if smt_col or fg_col:
        mask = pd.Series(False, index=df.index)
        if smt_col:
            mask = mask | df[smt_col].fillna("").astype(str).str.strip().ne("")
        if fg_col:
            mask = mask | df[fg_col].fillna("").astype(str).str.strip().ne("")
        df = df[mask].copy()

    cols = list(df.columns)
    for idx, line in enumerate(LINES, start=1):
        base_col_idx = 11 + (idx - 1) * 2
        if base_col_idx < len(cols):
            flag_col = cols[base_col_idx]
            rev_col = cols[base_col_idx + 1] if (base_col_idx + 1) < len(cols) else None

            def _line_val(row):
                flag = row[flag_col]
                is_on = flag is True or str(flag).strip().upper() in ("TRUE", "1", "Y", "YES")
                if not is_on:
                    return ""
                if rev_col is not None and pd.notna(row[rev_col]) and str(row[rev_col]).strip() != "":
                    return str(row[rev_col]).strip()
                return "Y"

            df[line] = df.apply(_line_val, axis=1)
        else:
            df[line] = ""

    return df


def to_excel_bytes(df: pd.DataFrame) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="SMT Masterlist", index=False)
    return output.getvalue()


st.title("SMT Masterlist Interactive Production Dashboard")

uploaded = st.file_uploader("Upload SMT Masterlist (.xlsx or .csv)", type=["xlsx", "xlsm", "csv"])
if uploaded is None:
    st.info("Upload your **SMT Masterlist** `.xlsx` or `.csv` file above to load the dashboard, filter by SMT line, add rows, or update REV.")
    st.stop()

if "raw_df" not in st.session_state or st.session_state.get("file_name") != uploaded.name:
    st.session_state.raw_df = read_uploaded_file(uploaded)
    st.session_state.file_name = uploaded.name

raw_df = st.session_state.raw_df
clean_df = normalize_master(raw_df)

cust_col = next((c for c in clean_df.columns if "customer" in str(c).lower()), None)
model_col = next((c for c in clean_df.columns if str(c).strip().lower() == "model"), None)
side_col = next((c for c in clean_df.columns if "side" in str(c).lower()), None)
smt_col = next((c for c in raw_df.columns if "smt p/n" in str(c).lower()), None)
fg_col = next((c for c in raw_df.columns if "fg p/n" in str(c).lower()), None)

st.sidebar.header("Filters")
filtered_df = clean_df.copy()

if cust_col:
    cust_opts = ["All"] + sorted(filtered_df[cust_col].dropna().astype(str).unique().tolist())
    sel_cust = st.sidebar.selectbox("Customer", cust_opts)
    if sel_cust != "All":
        filtered_df = filtered_df[filtered_df[cust_col].astype(str) == sel_cust]

if model_col:
    model_opts = ["All"] + sorted(filtered_df[model_col].dropna().astype(str).unique().tolist())
    sel_model = st.sidebar.selectbox("Model", model_opts)
    if sel_model != "All":
        filtered_df = filtered_df[filtered_df[model_col].astype(str) == sel_model]

if side_col:
    side_opts = ["All"] + sorted(filtered_df[side_col].dropna().astype(str).unique().tolist())
    sel_side = st.sidebar.selectbox("Board Side", side_opts)
    if sel_side != "All":
        filtered_df = filtered_df[filtered_df[side_col].astype(str) == sel_side]

line_counts = {line: int((filtered_df[line].astype(str).str.strip() != "").sum()) for line in LINES}
chart_df = pd.DataFrame({
    "SMT Line": list(line_counts.keys()),
    "Qualified PCBAs": list(line_counts.values()),
})

k1, k2, k3, k4 = st.columns(4)
k1.metric("Visible PCBAs", len(filtered_df))
k2.metric("Active SMT Lines", sum(1 for v in line_counts.values() if v > 0))
k3.metric("Peak Line Load", max(line_counts.values()) if line_counts else 0)
k4.metric("Total Line Slots", sum(line_counts.values()))

st.subheader("Qualified PCBA Load per SMT Line (S1–S20)")
st.bar_chart(chart_df.set_index("SMT Line")["Qualified PCBAs"])

selected_line = st.selectbox("Select SMT Line to filter & display models", LINES, index=5)
qty_displayed = line_counts[selected_line]
line_rows = filtered_df[filtered_df[selected_line].astype(str).str.strip() != ""]
if qty_displayed > 0:
    line_rows = line_rows.head(qty_displayed)
else:
    line_rows = line_rows.iloc[0:0]

st.subheader(f"Selected Line Detail List — {selected_line} (Displayed Qty: {qty_displayed})")
preferred_cols = [c for c in [cust_col, model_col, side_col] if c is not None] + [
    c for c in clean_df.columns
    if any(k in str(c).lower() for k in ["board", "pcb p/n", "smt p/n", "dip p/n", "fg p/n"])
] + [selected_line]
visible_cols = [c for c in preferred_cols if c in line_rows.columns]
st.dataframe(line_rows[visible_cols], use_container_width=True, hide_index=True)

with st.expander("Add Row or Update REV in SMT Masterlist"):
    mode = st.radio("Select Action", ["Add New Row", "Update REV"], horizontal=True)

    if mode == "Add New Row":
        with st.form("add_row_form"):
            c_in = st.text_input("Customer")
            m_in = st.text_input("Model")
            b_in = st.text_input("PCB Board Name")
            pcb_in = st.text_input("PCB P/N")
            smt_in = st.text_input("SMT P/N")
            fg_in = st.text_input("FG P/N")
            l_in = st.selectbox("Assign SMT Line", LINES)
            rev_in = st.text_input("Line REV (optional, defaults to Y)", value="Y")
            save_add = st.form_submit_button("Add Row")

            if save_add and (smt_in.strip() or fg_in.strip()):
                new_row = {col: None for col in raw_df.columns}
                for col in raw_df.columns:
                    low = str(col).lower()
                    if "customer" in low and c_in.strip():
                        new_row[col] = c_in.strip()
                    elif low == "model" and m_in.strip():
                        new_row[col] = m_in.strip()
                    elif "board" in low and b_in.strip():
                        new_row[col] = b_in.strip()
                    elif "pcb p/n" in low and pcb_in.strip():
                        new_row[col] = pcb_in.strip()
                    elif "smt p/n" in low and smt_in.strip():
                        new_row[col] = smt_in.strip()
                    elif "fg p/n" in low and fg_in.strip():
                        new_row[col] = fg_in.strip()

                line_idx = int(l_in[1:]) - 1
                base_col_idx = 11 + line_idx * 2
                cols_r = list(raw_df.columns)
                if base_col_idx < len(cols_r):
                    new_row[cols_r[base_col_idx]] = True
                    if base_col_idx + 1 < len(cols_r):
                        new_row[cols_r[base_col_idx + 1]] = rev_in.strip() or "Y"

                st.session_state.raw_df = pd.concat([raw_df, pd.DataFrame([new_row])], ignore_index=True)
                st.success(f"Added row for `{smt_in.strip() or fg_in.strip()}` on `{l_in}`.")
                st.rerun()

    else:
        with st.form("update_rev_form"):
            pn_in = st.text_input("Enter SMT P/N, PCB P/N, or FG P/N")
            l_upd = st.selectbox("SMT Line to Update", LINES)
            rev_new = st.text_input("New REV Value")
            save_rev = st.form_submit_button("Update REV")

            if save_rev and pn_in.strip() and rev_new.strip():
                updated = raw_df.copy()
                mask = pd.Series(False, index=updated.index)
                for col in updated.columns:
                    if any(k in str(col).lower() for k in ["smt p/n", "pcb p/n", "fg p/n"]):
                        mask = mask | updated[col].fillna("").astype(str).str.strip().str.lower().eq(pn_in.strip().lower())

                if mask.any():
                    line_idx = int(l_upd[1:]) - 1
                    base_col_idx = 11 + line_idx * 2
                    cols_r = list(updated.columns)
                    if base_col_idx + 1 < len(cols_r):
                        updated.loc[mask, cols_r[base_col_idx]] = True
                        updated.loc[mask, cols_r[base_col_idx + 1]] = rev_new.strip()
                    st.session_state.raw_df = updated
                    st.success(f"Updated `{l_upd}` REV to `{rev_new.strip()}` for `{pn_in.strip()}`.")
                    st.rerun()
                else:
                    st.warning(f"No matching row found for `{pn_in.strip()}`.")

st.download_button(
    label="Download Updated SMT Masterlist (.xlsx)",
    data=to_excel_bytes(st.session_state.raw_df),
    file_name="SMT_Masterlist_Updated.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
