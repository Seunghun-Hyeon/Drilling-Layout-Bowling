import streamlit as st
from config_presets import load_presets, apply_preset_to_state
from sidebar_ui import render_sidebar
from physics_engine import run_simulation
from visualizer_3d import render_3d_charts

st.set_page_config(page_title="Bowling 3D Layout & Track Simulator", layout="wide")
st.title("🎳 볼링 지공 레이아웃 & 코어 활성화 3D 시뮬레이터")

presets = load_presets()

if "initialized" not in st.session_state:
    apply_preset_to_state(presets["Awesome_data"])
    st.session_state["active_preset_name"] = "Awesome_data"
    st.session_state["initialized"] = True

# 상단 저장 프리셋 원클릭 선택 바
st.markdown("#### 📂 저장된 선수/데이터 프리셋 (클릭 시 즉시 적용)")
preset_names = list(presets.keys())
btn_cols = st.columns(min(len(preset_names) + 1, 6))

for idx, p_name in enumerate(preset_names):
    with btn_cols[idx % 6]:
        is_active = (st.session_state.get("active_preset_name") == p_name)
        btn_label = f"✅ {p_name}" if is_active else f"📌 {p_name}"
        if st.button(btn_label, key=f"btn_load_{p_name}", use_container_width=True):
            apply_preset_to_state(presets[p_name])
            st.session_state["active_preset_name"] = p_name
            st.rerun()

st.divider()

# 1. 사이드바 입력 수집
params = render_sidebar(presets)

# 2. 물리 & 트랙 플레어 연산 수행
sim_results = run_simulation(params)

# 3. 상단 KPI 지표 출력 (빈 컬럼 없이 2열 균등 배치)
kpi1, kpi2 = st.columns(2)
kpi1.metric(
    "실제 전개 플레어 폭 / 코어 활성화율",
    f"{sim_results['flare_potential_inch']:.2f}\" ({sim_results['activation_pct']:.0f}%)",
    f"총 {sim_results['total_revolutions']:.1f}회전 주행"
)
kpi2.metric(
    f"트랙 판정: {sim_results['track_category']}",
    f"홀 여유 {max(0.0, sim_results['min_hole_dist_inch']):.2f} inch",
    sim_results['track_desc']
)

# 3-1. 공장 스펙 vs 드릴 후 스펙 비교
ds = sim_results["drilled_specs"]
spec_source = "드릴 후 스펙으로 시뮬레이션 중" if params.get("use_drilled_specs", True) else "공장 스펙으로 시뮬레이션 중"
st.markdown(f"#### 🔩 공장 스펙 → 드릴 후 스펙 ({spec_source})")
d1, d2, d3, d4 = st.columns(4)
d1.metric("RG (최저)", f"{ds['rg']:.3f}", f"{ds['rg'] - ds['factory_rg']:+.4f} (공장 {ds['factory_rg']:.3f})", delta_color="off")
d2.metric("Total Diff", f"{ds['diff']:.4f}", f"{ds['diff'] - ds['factory_diff']:+.4f} (공장 {ds['factory_diff']:.3f})", delta_color="off")
d3.metric("Int Diff", f"{ds['int_diff']:.4f}", f"{ds['int_diff'] - ds['factory_int_diff']:+.4f} (공장 {ds['factory_int_diff']:.3f})", delta_color="off")
psa_shift_str = f"{ds['psa_shift_inch']:.3f}\"" if ds["factory_int_diff"] >= 0.004 else "— (대칭)"
d4.metric("Pin / PSA 축 이동", f"{ds['pin_shift_inch']:.3f}\" / {psa_shift_str}", f"제거 {ds['removed_oz']:.2f} oz → {ds['drilled_weight_lb']:.2f} lb", delta_color="off")
st.caption(
    f"정적 밸런스 (표면 등가): 탑 {ds['top_weight_oz']:+.2f} oz · "
    f"사이드(+우/PAP쪽) {ds['side_weight_oz']:+.2f} oz · 핑거(+)/엄지(−) {ds['finger_weight_oz']:+.2f} oz "
    f"— 홀은 원통, 외피 밀도는 공 평균 밀도로 근사"
)

# 4. 듀얼 3D 시각화 렌더링
render_3d_charts(params, sim_results)