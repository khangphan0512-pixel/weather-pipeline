import contextlib
import sqlite3
from pathlib import Path

import polars as pl
import streamlit as st

DB_PATH = Path("data/weather/weather.db")

st.set_page_config(page_title="Daily Weather Dashboard", layout="wide")
st.title("Daily Weather Pipeline Dashboard")

if not DB_PATH.exists():
    st.warning("Chưa có file database. Hãy chạy `python -m weather.run` trước.")
    st.stop()

tab_data, tab_runs = st.tabs(["Dữ liệu thời tiết", "Lịch sử chạy"])

with contextlib.closing(sqlite3.connect(DB_PATH)) as conn:
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    df = (
        pl.read_database("SELECT * FROM daily_weather ORDER BY day, city", conn)
        if "daily_weather" in tables
        else pl.DataFrame()
    )
    runs_df = (
        pl.read_database("SELECT * FROM pipeline_runs ORDER BY run_id DESC", conn)
        if "pipeline_runs" in tables
        else pl.DataFrame()
    )

# --- TAB 1: DỮ LIỆU THỜI TIẾT ---
with tab_data:
    if df.is_empty():
        st.info("Bảng daily_weather đang trống.")
    else:
        cities = sorted(df["city"].unique().to_list())
        selected_cities = st.sidebar.multiselect("Chọn thành phố", cities, default=cities)
        st.sidebar.caption(f"Dữ liệu hiện có: {df['day'].min()} → {df['day'].max()}")

        filtered = df.filter(pl.col("city").is_in(selected_cities))

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Tổng số dòng", filtered.height)
        c2.metric("Số thành phố", filtered["city"].n_unique())
        c3.metric("Nhiệt độ TB (°C)", f"{filtered['temp_mean'].mean():.1f}" if filtered.height else "N/A")
        c4.metric("Tổng lượng mưa (mm)", f"{filtered['rain_mm'].sum():.1f}" if filtered.height else "N/A")

        st.subheader("Nhiệt độ trung bình theo ngày (°C)")
        temp_pivot = (
            filtered.pivot(on="city", index="day", values="temp_mean")
            .sort("day")
            .to_pandas()
            .set_index("day")
        )
        st.line_chart(temp_pivot)

        st.subheader("Tổng lượng mưa theo ngày (mm)")
        rain_pivot = (
            filtered.pivot(on="city", index="day", values="rain_mm")
            .sort("day")
            .to_pandas()
            .set_index("day")
        )
        st.bar_chart(rain_pivot)

        st.subheader("Tổng hợp theo thành phố")
        summary = (
            filtered.group_by("city")
            .agg(
                pl.len().alias("days"),
                pl.col("temp_mean").mean().round(1).alias("avg_c"),
                pl.col("temp_max").max().round(1).alias("max_c"),
                pl.col("rain_mm").sum().round(1).alias("rain_mm"),
                (pl.col("rain_mm") >= 1).sum().alias("rainy_days"),
            )
            .sort("avg_c", descending=True)
        )
        st.dataframe(summary.to_pandas(), use_container_width=True)

        with st.expander("Xem dữ liệu chi tiết từng ngày"):
            st.dataframe(filtered.to_pandas(), use_container_width=True)

# --- TAB 2: LỊCH SỬ CHẠY ---
with tab_runs:
    if runs_df.is_empty():
        st.info("Chưa có lịch sử chạy. Hãy chạy `python -m weather.run` để ghi log.")
    else:
        total_runs = runs_df.height
        success_runs = runs_df.filter(pl.col("status") == "SUCCESS").height
        failed_runs = total_runs - success_runs
        last_status = runs_df["status"][0]

        r1, r2, r3, r4 = st.columns(4)
        r1.metric("Tổng số lần chạy", total_runs)
        r2.metric("Thành công", success_runs)
        r3.metric("Thất bại", failed_runs)
        r4.metric("Lần chạy gần nhất", last_status)

        st.subheader("Nhật ký thực thi (mới nhất ở trên)")
        st.dataframe(runs_df.to_pandas(), use_container_width=True, hide_index=True)

        failed_df = runs_df.filter(pl.col("status") == "FAILED")
        if not failed_df.is_empty():
            with st.expander(f"Xem riêng {failed_df.height} lần chạy lỗi"):
                st.dataframe(
                    failed_df.select(["run_id", "started_at", "start_date", "end_date", "error_message"]).to_pandas(),
                    use_container_width=True,
                    hide_index=True,
                )