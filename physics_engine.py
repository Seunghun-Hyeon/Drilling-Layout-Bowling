import numpy as np
from config_presets import BALL_RADIUS
from sphere_math import move_on_sphere, rotate_tangent, intersect_two_sphere_circles
from ball_inertia import compute_drilled_specs, FINGER_HOLE_RADIUS, THUMB_HOLE_RADIUS

# 업계 플레어 포텐셜 스케일: Total Diff → 최대 플레어 (inch, Pin-to-PAP 3⅜" 이상적 레이아웃 기준)
#   Low Diff(≤0.020) 0~2" · Medium(0.020~0.040) 2~4" · High(0.040+) 4~6.5"
FLARE_TABLE_DIFF = [0.000, 0.010, 0.020, 0.030, 0.040, 0.050, 0.060, 0.065]
FLARE_TABLE_INCH = [0.00, 1.00, 2.00, 3.00, 4.25, 5.50, 6.50, 6.90]
FLARE_LAYOUT_MAX = 1.15     # 레이아웃 계수 상한 (이상적 레이아웃에서 잠재치의 최대 1.15배)

# 위 표는 기준 볼러(350rpm · 축 회전 45° · 틸트 15°) 기준 포텐셜.
# 기준 볼러가 롤 전까지 쌓는 유효 회전수 → 이만큼 돌면 표의 플레어에 도달.
# 회전수·축 회전이 큰 볼러(크랭커·덤리스·투핸드)는 롤 전 유효 회전수가 많아 플레어가 더 넓고,
# 스트로커는 더 좁다 (따로 배율을 곱하지 않음)
TRACK_RING_WIDTH_INCH = 0.125                        # 오일 링(트랙) 한 줄의 폭 (1/8")
TRACK_HALF_WIDTH_RAD = (TRACK_RING_WIDTH_INCH / 2.0) / BALL_RADIUS
RING_EVERY_REVS = 1.0                                # 실제 볼처럼 1회전마다 오일 링 1줄
TRACK_BAND_LIFT = 1.004                             # 플레어 면과 겹쳐 깜빡이지 않게 표면 위로 살짝 띄움

HOOK_GAIN = 0.082           # [비대칭] 훅 가속 계수 (회전 속도 × 마찰 × 코어 강도에 곱함)

# [대칭 볼 전용]
GRAVITY_FPS2 = 32.174                       # 중력가속도 (ft/s²) — 슬립 마찰 가속 = μ·g
ROLL_SLIP_FPS = 0.05                        # 접촉점 미끄럼 속도가 이 값 이하면 롤로 판정 (ft/s)
SYM_RING_MIN_GAP_INCH = 0.02                # 직전 링보다 이만큼도 안 벌어지면(축 정지) 링 생략

HEAD_FLARE_MULT = 2.0      # 헤드(스키드) 구간 축 이동 배율 — 헤드 링 간격 2배, 이후 링은 그만큼 뒤로 밀림

TRACK_SPREAD_MULT = 1.3     # 전체 축 이동량 배율 — 모든 구간 링 간격 1.3배 (최종 플레어도 1.3배)

FLARE_REF_EFF_REVS = 27.0   # 현재 프리셋 볼·레인 6종에서 기준 볼러 평균 (17.5~32.5)

def run_simulation(p):
    # 1. 그립 홀 및 PAP 좌표 계산
    grip_center_dir = np.array([0.0, -1.0, 0.0])  # 정면(-Y) = 그립 중심(CG)

    if p["has_thumb"]:
        half_span = p["span_inch"] / 2.0
        finger_bridge_center = move_on_sphere(grip_center_dir, np.array([0.0, 0.0, 1.0]), half_span)
        middle_dir = move_on_sphere(finger_bridge_center, np.array([-1.0, 0.0, 0.0]), 0.55)
        ring_dir   = move_on_sphere(finger_bridge_center, np.array([1.0, 0.0, 0.0]), 0.55)

        vertical_span_comp = np.sqrt(max(0.0, p["span_inch"]**2 - p["thumb_offset"]**2))
        thumb_base_dir = move_on_sphere(finger_bridge_center, np.array([0.0, 0.0, -1.0]), vertical_span_comp)
        thumb_dir = move_on_sphere(thumb_base_dir, np.array([-1.0, 0.0, 0.0]), p["thumb_offset"])
    else:
        finger_bridge_center = move_on_sphere(grip_center_dir, np.array([0.0, 0.0, 1.0]), 0.3)
        middle_dir = move_on_sphere(finger_bridge_center, np.array([-1.0, 0.0, 0.0]), 0.55)
        ring_dir   = move_on_sphere(finger_bridge_center, np.array([1.0, 0.0, 0.0]), 0.55)
        thumb_dir  = None

    pap_temp = move_on_sphere(grip_center_dir, np.array([1.0, 0.0, 0.0]), p["pap_x"])
    up_dir = np.array([0.0, 0.0, 1.0]) if p["pap_y"] >= 0 else np.array([0.0, 0.0, -1.0])
    pap_vec = move_on_sphere(pap_temp, up_dir, abs(p["pap_y"]))

    val_up_tangent = np.array([0.0, 0.0, 1.0]) - np.dot(np.array([0.0, 0.0, 1.0]), pap_vec) * pap_vec
    val_up_tangent /= np.linalg.norm(val_up_tangent)

    # 2. 레이아웃 시스템별 Pin / PSA 계산 및 등가 각도 추출
    layout_system = p["layout_system"]
    pin_to_psa = p["pin_to_psa"]

    if "Dual Angle" in layout_system:
        pin_dir_from_pap = rotate_tangent(pap_vec, val_up_tangent, +p["val_angle"])
        pin_vec = move_on_sphere(pap_vec, pin_dir_from_pap, p["pin_to_pap"])

        pin_to_pap_tangent = pap_vec - np.dot(pap_vec, pin_vec) * pin_vec
        pin_to_pap_tangent /= np.linalg.norm(pin_to_pap_tangent)

        psa_dir_from_pin = rotate_tangent(pin_vec, pin_to_pap_tangent, -p["drill_angle"])
        psa_vec = move_on_sphere(pin_vec, psa_dir_from_pin, pin_to_psa)

        layout_summary_str = f"Dual Angle: {p['drill_angle']}° × {p['pin_to_pap']:.3f}\" × {p['val_angle']}°"
        effective_drill_deg = float(p["drill_angle"])
        effective_val_deg = float(p["val_angle"])

    elif "2LS" in layout_system:
        prefer_pin = np.array([-0.2, -0.4, 0.9])
        pin_vec = intersect_two_sphere_circles(pap_vec, p["ls2_pin_pap"], grip_center_dir, p["ls2_pin_cog"], prefer_dir=prefer_pin)

        pin_to_pap_tangent = pap_vec - np.dot(pap_vec, pin_vec) * pin_vec
        if np.linalg.norm(pin_to_pap_tangent) > 1e-6:
            pin_to_pap_tangent /= np.linalg.norm(pin_to_pap_tangent)
        else:
            pin_to_pap_tangent = np.array([1.0, 0.0, 0.0])

        equiv_drill_angle = np.clip((p["ls2_buffer"] / 6.75) * 90.0, 15.0, 95.0)
        psa_dir_from_pin = rotate_tangent(pin_vec, pin_to_pap_tangent, -equiv_drill_angle)
        psa_vec = move_on_sphere(pin_vec, psa_dir_from_pin, pin_to_psa)

        effective_drill_deg = float(equiv_drill_angle)
        effective_val_deg = float(np.clip(90.0 - (p["ls2_buffer"] * 10.0), 15.0, 80.0))
        layout_summary_str = f"2LS: {p['ls2_pin_pap']:.3f}\" × {p['ls2_pin_cog']:.3f}\" × {p['ls2_buffer']:.3f}\""

    elif "VLS" in layout_system:
        sin_val = np.clip(np.sin(p["vls_pin_val"] / BALL_RADIUS) / max(1e-4, np.sin(p["vls_pin_pap"] / BALL_RADIUS)), 0.0, 1.0)
        calc_val_deg = np.degrees(np.arcsin(sin_val))
        if "Down" in p["vls_pin_pos"]:
            calc_val_deg = 180.0 - calc_val_deg

        pin_dir_from_pap = rotate_tangent(pap_vec, val_up_tangent, +calc_val_deg)
        pin_vec = move_on_sphere(pap_vec, pin_dir_from_pap, p["vls_pin_pap"])

        prefer_psa = np.array([0.3, -0.5, -0.8])
        psa_vec = intersect_two_sphere_circles(pin_vec, pin_to_psa, pap_vec, p["vls_psa_pap"], prefer_dir=prefer_psa)

        layout_summary_str = f"VLS: {p['vls_pin_pap']:.3f}\" × {p['vls_psa_pap']:.3f}\" × {p['vls_pin_val']:.3f}\""
        effective_val_deg = float(calc_val_deg)
        effective_drill_deg = float(np.clip((p["vls_psa_pap"] / 6.75) * 90.0, 15.0, 90.0))

    pin_pos = pin_vec * BALL_RADIUS
    psa_pos = psa_vec * BALL_RADIUS

    # 3. 코어 3축 정렬 (X=Pin 최저 RG, Y=PSA 최고 RG, Z=중간 RG)
    x_core_pin = pin_vec / np.linalg.norm(pin_vec)
    y_core_psa = psa_vec - np.dot(psa_vec, x_core_pin) * x_core_pin
    if np.linalg.norm(y_core_psa) > 1e-6:
        y_core_psa /= np.linalg.norm(y_core_psa)
    else:
        y_core_psa = val_up_tangent
    z_core_mid = np.cross(x_core_pin, y_core_psa)
    core_rot_matrix = np.column_stack([x_core_pin, y_core_psa, z_core_mid])

    # 3-1. 지공 홀을 관성 텐서에서 빼서 드릴 후 RG / Diff / Int Diff 계산
    drill_holes = [
        (middle_dir, FINGER_HOLE_RADIUS, p.get("finger_depth", 2.0)),
        (ring_dir, FINGER_HOLE_RADIUS, p.get("finger_depth", 2.0)),
    ]
    if p["has_thumb"] and thumb_dir is not None:
        drill_holes.append((thumb_dir, THUMB_HOLE_RADIUS, p.get("thumb_depth", 2.75)))

    drilled_specs = compute_drilled_specs(
        p["rg"], p["diff"], p["int_diff"], core_rot_matrix, drill_holes,
        ball_weight_lb=p.get("ball_weight_lb", 15.0),
        top_weight_oz=p.get("top_weight_oz", 2.5),
        cg_dir=grip_center_dir,
    )
    if p.get("use_drilled_specs", True):
        rg, diff, int_diff = drilled_specs["rg"], drilled_specs["diff"], drilled_specs["int_diff"]
    else:
        rg, diff, int_diff = p["rg"], p["diff"], p["int_diff"]

    cx_len = 3.0
    cy_len = 2.1 * (1.0 - diff * 3.0)
    cz_len = cy_len * (1.0 - int_diff * 8.0)

    u = np.linspace(0, 2 * np.pi, 32)
    v = np.linspace(0, np.pi, 32)
    core_pts = np.stack([
        (cx_len * np.cos(v)[None, :] * np.ones_like(u)[:, None]).flatten(),
        (cy_len * np.outer(np.cos(u), np.sin(v))).flatten(),
        (cz_len * np.outer(np.sin(u), np.sin(v))).flatten()
    ], axis=1) @ core_rot_matrix.T
    rc_x = core_pts[:, 0].reshape((32, 32))
    rc_y = core_pts[:, 1].reshape((32, 32))
    rc_z = core_pts[:, 2].reshape((32, 32))

    # =========================================================================
    # 4. [레이아웃 3요소(Pin-to-PAP · Drilling Angle · VAL Angle) + 코어] 플레어 엔진
    # =========================================================================
    spin_axis_init = pap_vec / np.linalg.norm(pap_vec)

    # [요소 1] Pin-to-PAP 거리에 따른 플레어 효율:
    # - 3.375"(45도) 부근에서 최대 플레어
    # - 0"(0도) 또는 6.75"(90도)에 가까워질수록 0으로 수렴 (핀이 PAP나 적도에 붙으면 플레어 감소)
    # - √sin(2θ): 4~5½" 구간은 완만하게 감소 (5" ≈ 85%, 6" ≈ 60%)
    pin_to_pap_rad = np.arccos(np.clip(np.dot(spin_axis_init, x_core_pin), -1.0, 1.0))
    pin_pap_flare_eff = float(np.sqrt(abs(np.sin(2.0 * min(pin_to_pap_rad, np.pi - pin_to_pap_rad)))))

    # [요소 2] Drilling Angle (드릴링 각도)에 따른 플레어 폭 & 반응 시점:
    # - 작은 드릴링 각도(10~30°): PSA가 PAP에서 멀리 배치 -> 코어 회전축 이동 폭이 넓고 조기 반응 (+효율)
    # - 큰 드릴링 각도(65~90°): PSA가 PAP 쪽에 가까이 배치 -> 회전축 이동 폭이 줄고 플레어 억제 (-효율)
    drill_angle_norm = np.clip((effective_drill_deg - 10.0) / 80.0, 0.0, 1.0)  # 0.0(10°) ~ 1.0(90°)
    # 대칭 코어도 드릴링 각도에 따른 코어 질량 비대칭(엄지/핑거 홀 무게 배분) 영향을 약하게 받고,
    # 비대칭 코어(INT > 0)는 드릴링 각도 영향을 크게 받음
    asym_strength = np.clip(int_diff / 0.020, 0.15, 1.0)
    drill_flare_mult = 1.0 + asym_strength * (0.22 - 0.44 * drill_angle_norm)  # 10°일 때 +22%, 90°일 때 -22%
    drill_timing_mult = 1.25 - 0.50 * drill_angle_norm  # 10°일 때 1.25배 빠르게 전개, 90°일 때 0.75배 지연

    # [요소 3] VAL Angle (VAL 라인 각도)에 따른 플레어 폭 & 앞/뒤 전개 배분:
    # - 작은 VAL 각도(10~30°): 핀이 VAL 라인에 밀착 -> 코어가 즉각 반응해 앞쪽부터 넓게 플레어 전개
    # - 큰 VAL 각도(65~90°): 핀이 VAL 라인에서 멀어짐 -> 초반 플레어가 좁게 억제되고 백엔드에서 뒤늦게 전개
    val_deg_folded = min(effective_val_deg, 180.0 - effective_val_deg)  # Pin Down(90~180°) 대칭 처리
    val_angle_norm = np.clip((val_deg_folded - 10.0) / 80.0, 0.0, 1.0)  # 0.0(10°) ~ 1.0(90°)
    val_flare_mult = 1.14 - 0.32 * (val_angle_norm ** 1.15)  # 10°일 때 1.14배, 90°일 때 0.82배
    val_early_rate = 1.35 - 0.70 * val_angle_norm  # 앞구간 전개 속도 (10°: 1.35배 조기 전개, 90°: 0.65배 억제)
    val_late_rate  = 0.85 + 0.45 * val_angle_norm  # 뒷구간 전개 속도 (90°일 때 백엔드에서 뒤늦게 벌어짐)

    # 최종 목표 회전축(PSA 또는 대칭 코어 적도면) 및 각도 갭 계산
    # 대칭/비대칭은 볼 고유 성질 → 공장 스펙 Int Diff로 판정 (지공 홀로 생기는 미세한 비대칭은 무시)
    is_asymmetric = (p["int_diff"] >= 0.004)
    # 축 이동 방향은 대칭·비대칭 모두 같은 방식(레이아웃이 정한 PSA 방향) — 대칭은 트랙 모양은 같고 폭만 작게
    target_spin_axis = psa_vec if np.dot(spin_axis_init, psa_vec) >= 0 else -psa_vec
    target_spin_axis /= np.linalg.norm(target_spin_axis)
    total_axis_gap_rad = np.arccos(np.clip(np.dot(spin_axis_init, target_spin_axis), -1.0, 1.0))
    if is_asymmetric:
        psa_gap_eff = np.sin(min(total_axis_gap_rad, np.pi / 2.0))
        blend_ratio = np.clip(int_diff / 0.022, 0.0, 0.55)
        base_layout_eff = (1.0 - blend_ratio) * pin_pap_flare_eff + blend_ratio * psa_gap_eff
    else:
        # 대칭: MB가 없으므로 Pin-to-PAP 효율만 (Int Diff 보너스·PSA 효과 없음 → 같은 Diff 비대칭보다 트랙이 작음)
        base_layout_eff = pin_pap_flare_eff

    # 3가지 레이아웃 요소가 모두 곱해진 종합 레이아웃 계수
    combined_layout_factor = np.clip(
        (0.08 + 0.92 * base_layout_eff) * drill_flare_mult * val_flare_mult,
        0.05, 1.35
    )

    # (1) 볼 + 레이아웃이 허용하는 최대 플레어 (inch)
    #     업계 Diff 스케일 × Int Diff 보정(최대 +10%) × 레이아웃 계수(Pin-to-PAP·Drilling·VAL)
    int_flare_boost = 1.0 + np.clip(int_diff / 0.030, 0.0, 1.0) * 0.10
    ball_potential_inch = float(np.interp(diff, FLARE_TABLE_DIFF, FLARE_TABLE_INCH)) * int_flare_boost
    # 축 회전 계수: 45°=1.0, 스피너(0°)는 작게, 고회전축은 최대 1.2배
    rot_flare_factor = float(np.clip(
        np.sqrt(max(np.sin(np.radians(p["axis_rot"])), 0.05) / np.sin(np.radians(45.0))), 0.3, 1.2))
    # 기준 볼러(350rpm · 축 회전 45° · 틸트 15°)가 이 볼·레이아웃으로 만드는 플레어 (inch)
    target_flare_inch = ball_potential_inch * min(combined_layout_factor, FLARE_LAYOUT_MAX)

    # (2) 축 이동 = 유효 회전수 1회당 일정량씩, 롤 진입 전까지 꾸준히 (천장 없음)
    #     유효 회전수 = 회전수 × 구간 가중치 × 틸트 감쇠(cos³) × 축 회전 계수
    #     → RPM↑·스피드↓·축 회전↑ 이면 롤 전 회전수가 많아 플레어↑, 틸트↑ 이면 플레어↓
    #     기준 볼러의 유효 회전수(FLARE_REF_EFF_REVS)만큼 돌면 target_flare_inch 에 도달
    flare_per_eff_rev_rad = TRACK_SPREAD_MULT * (target_flare_inch / BALL_RADIUS) / FLARE_REF_EFF_REVS
    effective_flare_revs = 0.0

    # RG(관성모멘트): 축 이동 시작 시점과 전개 속도 제어
    rg_norm = np.clip((2.55 - rg) / 0.12, -1.0, 1.2)
    rg_activation_speed = np.clip(1.0 + rg_norm * 0.65, 0.35, 1.75)

    rg_skid_offset = ((rg - 2.50) / 0.15) * 0.09
    cover_skid_map = {
        "솔리드 리액티브 (Solid - 강한 오일 마찰)": -0.07,
        "하이브리드 리액티브 (Hybrid)": 0.00,
        "펄 리액티브 (Pearl - 긴 스키드/백엔드)": +0.08,
        "우레탄 (Urethane - 컨트롤)": -0.10,
        "플라스틱 / 폴리에스터 (스페어용)": +0.25
    }
    grit_skid_offset = ((p["surface_grit"] - 2000) / 2000.0) * 0.05
    # VAL 각도가 작고 드릴링 각도가 작을수록 스키드 구간이 짧아지고 조기 반응
    layout_skid_offset = -0.045 * (1.0 - val_angle_norm) - 0.025 * (1.0 - drill_angle_norm)
    oil_length = p["oil_length"]
    skid_end_ft = oil_length * np.clip(
        0.52 + rg_skid_offset + cover_skid_map.get(p["cover_type"], 0.0) + grit_skid_offset + layout_skid_offset,
        0.28, 0.78
    )

    cover_friction_map = {
        "솔리드 리액티브 (Solid - 강한 오일 마찰)": 1.28,
        "하이브리드 리액티브 (Hybrid)": 1.05,
        "펄 리액티브 (Pearl - 긴 스키드/백엔드)": 0.92,
        "우레탄 (Urethane - 컨트롤)": 0.72,
        "플라스틱 / 폴리에스터 (스페어용)": 0.20
    }
    cover_mult = cover_friction_map.get(p["cover_type"], 1.0)
    grit_mult = 1.0 + (2000 - p["surface_grit"]) / 4000.0
    total_surface_grip = cover_mult * grit_mult

    dt = 0.005
    y_ft = 0.0
    elapsed_time = 0.0
    start_board = p["start_board"]
    target_board = p["target_board"]
    x_board = float(start_board)

    speed_fps = p["speed_mph"] * 1.46667
    init_angle_rad = np.arctan2((target_board - start_board) * 1.06 / 12.0, 15.0)
    vx = speed_fps * np.sin(init_angle_rad)
    vy = speed_fps * np.cos(init_angle_rad)

    rpm = p["rpm"]
    omega = rpm * 2 * np.pi / 60.0
    curr_rot = np.radians(p["axis_rot"])
    curr_tilt = np.radians(p["axis_tilt"])

    # [대칭 볼 전용] 슬립(미끄럼) 기반 볼 모션
    #   굴림 속도 u = ω·r 의 전진/측면 성분 (틸트 성분 = 스피너 → 레인 미끄럼에 기여 안 함)
    #   볼 속도 v 와 u 의 차이(슬립)를 마찰이 줄여 나가며 측면 회전이 옆 방향 속도(훅)로 바뀌고,
    #   슬립이 0이 되면 롤. 훅 총량은 회전수·축 회전·RG가, 꺾이는 위치는 마찰(오일·커버·플레어)이 결정.
    spin_surface_fps = omega * (BALL_RADIUS / 12.0) * np.cos(curr_tilt)
    u_fwd = spin_surface_fps * np.cos(curr_rot)
    u_side = spin_surface_fps * np.sin(curr_rot)
    spin_coupling = (BALL_RADIUS / rg) ** 2   # 볼 속도 변화 1 당 굴림 속도 변화 — RG 낮을수록 빨리 롤
    slip_x = slip_y = slip = 0.0

    migrated_rad = 0.0
    axis_history_rad = []
    tilt_history_rad = []
    rev_history = []
    mb_response_factor = 1.0 + (int_diff * 16.0)
    asym_weight = np.clip(int_diff / 0.025, 0.0, 1.2)

    traj_x, traj_y = [], []
    breakpoint_ft = None
    max_right_board = start_board
    roll_start_ft = None

    while y_ft <= 60.0:
        traj_x.append(x_board)
        traj_y.append(y_ft)
        rev_history.append((rpm / 60.0) * elapsed_time)
        tilt_history_rad.append(curr_tilt)

        if x_board < max_right_board:
            max_right_board = x_board
            breakpoint_ft = y_ft

        if is_asymmetric:
            is_roll_phase = (curr_rot <= np.radians(12.0)) and (y_ft > oil_length * 0.85)
        else:
            slip_x, slip_y = vx - u_side, vy - u_fwd
            slip = float(np.hypot(slip_x, slip_y))
            is_roll_phase = slip <= ROLL_SLIP_FPS
        if is_roll_phase and roll_start_ft is None:
            roll_start_ft = y_ft

        # 구간별 마찰 및 세차 운동(축 이동) 가중치 — VAL/Drilling 각도에 따른 앞/뒤 전개 타이밍 반영
        if y_ft < skid_end_ft:
            zone_mu = 0.012
            # 헤드(스키드)에서도 회전수만큼 축 이동은 일어난다 (HEAD_FLARE_MULT 로 헤드 링 간격 조절)
            phase_flare_weight = HEAD_FLARE_MULT * (1.00 - 0.15 * min(1.0, asym_weight)) * rg_activation_speed * val_early_rate * drill_timing_mult
        elif y_ft < oil_length + 6.0:
            trans_progress = (y_ft - skid_end_ft) / max(1.0, (oil_length + 6.0) - skid_end_ft)
            zone_mu = 0.045 + 0.085 * (trans_progress ** 1.1)
            asym_snap = 1.0 + 0.45 * min(1.2, asym_weight) * np.sin(trans_progress * np.pi)
            val_trans_blend = (1.0 - trans_progress) * val_early_rate + trans_progress * val_late_rate
            phase_flare_weight = (1.50 + 0.85 * np.sin(trans_progress * np.pi)) * rg_activation_speed * asym_snap * val_trans_blend * drill_timing_mult
        else:
            zone_mu = 0.235
            # 백엔드(훅 구간)에서도 롤 전까지 축 이동은 계속된다
            phase_flare_weight = 1.00 * rg_activation_speed * val_late_rate

        # 롤 구간에 들어가면 축 이동(플레어)은 멈춘다
        d_rad = 0.0
        if diff > 0.001 and roll_start_ft is None:
            tilt_factor = np.cos(curr_tilt) ** 3
            d_eff = (rpm / 60.0) * dt * phase_flare_weight * tilt_factor * rot_flare_factor
            effective_flare_revs += d_eff
            # 천장 없이 꾸준히 이동 (대칭·비대칭 공통)
            # π(반대편 극점, 13.5")를 넘으면 축이 되돌아오는 것으로 계산되므로 수학적 보호용으로만 자름
            d_rad = min(flare_per_eff_rev_rad * d_eff, np.pi - migrated_rad)
        migrated_rad += d_rad

        axis_history_rad.append(migrated_rad)

        flare_rate_boost = 1.0 + (d_rad / dt) * 1.15
        cumulative_flare_grip = 1.0 + (migrated_rad * BALL_RADIUS) * 0.06
        mu = zone_mu * total_surface_grip * flare_rate_boost * cumulative_flare_grip

        if curr_tilt < 0:
            tilt_eff = 1.05
            curr_tilt = min(0.0, curr_tilt + mu * 1.4 * dt)
        else:
            tilt_eff = np.cos(curr_tilt)
            if mu > 0.05:
                curr_tilt = max(0.0, curr_tilt - mu * 1.1 * dt)

        if is_asymmetric:
            # [비대칭] 기존 훅 모델
            core_power = ((diff * 45.0) + (int_diff * 25.0)) * combined_layout_factor * rg_activation_speed
            active_core_factor = (1.0 + core_power * 0.85) * mb_response_factor
            hook_accel = mu * (omega * HOOK_GAIN) * np.sin(curr_rot) * tilt_eff * active_core_factor

            if y_ft > skid_end_ft:
                rot_decay = 1.2 if y_ft < oil_length else 3.4
                curr_rot = max(0.04, curr_rot - mu * rot_decay * dt)

            vx += hook_accel * dt
            vy -= mu * 1.15 * dt
        elif roll_start_ft is None and slip > ROLL_SLIP_FPS:
            # [대칭] 슬립 반대 방향 마찰: 볼 속도 ↓, 굴림 속도 ↑ → 슬립 감소 (넘치지 않게 남은 슬립까지만)
            slip_drop = min(mu * GRAVITY_FPS2 * (1.0 + spin_coupling) * dt, slip)
            dv = slip_drop / (1.0 + spin_coupling)
            dir_x, dir_y = slip_x / slip, slip_y / slip
            vx -= dv * dir_x
            vy -= dv * dir_y
            u_side += dv * spin_coupling * dir_x
            u_fwd += dv * spin_coupling * dir_y
        x_board += (vx * dt) * 12.0 / 1.06
        y_ft += vy * dt
        elapsed_time += dt

    total_revolutions = (rpm / 60.0) * elapsed_time
    flare_potential_inch = migrated_rad * BALL_RADIUS
    if roll_start_ft is None:
        roll_start_ft = min(58.0, (breakpoint_ft or oil_length) + 7.5)

    # 5. 오일 트랙 링 & 나비넥타이 면적 계산
    bowtie_normal = np.cross(spin_axis_init, target_spin_axis)
    if np.linalg.norm(bowtie_normal) > 1e-6 and flare_potential_inch > 0.15:
        bowtie_normal /= np.linalg.norm(bowtie_normal)
        bowtie_pt_vec = bowtie_normal if np.dot(bowtie_normal, grip_center_dir) >= 0 else -bowtie_normal
    else:
        bowtie_pt_vec = None

    track_rings = []
    track_bands = []
    track_y_positions = []
    min_hole_dist_inch = 99.0
    first_ring_thumb_dist = 99.0

    active_holes_with_rad = [(middle_dir, 0.45), (ring_dir, 0.45)]
    if p["has_thumb"] and thumb_dir is not None:
        active_holes_with_rad.append((thumb_dir, 0.52))

    theta = np.linspace(0, 2 * np.pi, 120)
    # 트랙 링 표시 틸트 = 그 시점의 실제 틸트 − 3° (레인 진행에 따라 틸트가 줄면 링이 커짐)
    TRACK_TILT_OFFSET_RAD = np.radians(3.0)
    display_track_tilt = float(p["axis_tilt"]) - 3.0

    precession_path_pts = []
    if total_axis_gap_rad > 1e-5:
        ortho_dir = target_spin_axis - np.dot(target_spin_axis, spin_axis_init) * spin_axis_init
        ortho_dir /= np.linalg.norm(ortho_dir)
    else:
        ortho_dir = y_core_psa

    # 링은 0.25회전부터 RING_EVERY_REVS 회전마다, 롤 진입 지점까지만 (롤 이후엔 축 이동이 없어 같은 자리에 겹침)
    ring_end_ft = min(56.0, roll_start_ft)
    ring_indices = []
    next_target_rev = 0.25
    for i in range(len(traj_y)):
        if traj_y[i] > ring_end_ft:
            break
        if rev_history[i] >= next_target_rev:
            next_target_rev += RING_EVERY_REVS
            # [대칭] 축이 안정 축에 도달해 더 움직이지 않으면 같은 자리에 겹치므로 그리지 않음
            if (not is_asymmetric and ring_indices and
                    (axis_history_rad[i] - axis_history_rad[ring_indices[-1]]) * BALL_RADIUS < SYM_RING_MIN_GAP_INCH):
                continue
            ring_indices.append(i)
    # 마지막 링은 롤 진입 지점에 — 직전 링과 너무 가까우면(직전 간격의 절반 미만) 새로 추가하지 않고
    # 마지막 링을 롤 지점으로 옮겨 겹쳐 보이지 않게 함
    end_idx = min(int(np.searchsorted(traj_y, ring_end_ft)), len(traj_y) - 1)
    if ring_indices and end_idx > ring_indices[-1]:
        last_gap = axis_history_rad[end_idx] - axis_history_rad[ring_indices[-1]]
        prev_gap = (axis_history_rad[ring_indices[-1]] - axis_history_rad[ring_indices[-2]]) if len(ring_indices) > 1 else 0.0
        if last_gap >= 0.5 * prev_gap:
            ring_indices.append(end_idx)
        elif len(ring_indices) > 1:
            ring_indices[-1] = end_idx

    for i in ring_indices:
        mig_r = axis_history_rad[i]
        curr_axis = np.cos(mig_r) * spin_axis_init + np.sin(mig_r) * ortho_dir
        curr_axis /= np.linalg.norm(curr_axis)
        precession_path_pts.append(curr_axis * (BALL_RADIUS * 1.01))

        ref = np.array([0.0, 0.0, 1.0]) if abs(curr_axis[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        u_vec = np.cross(curr_axis, ref)
        u_vec /= np.linalg.norm(u_vec)
        v_vec = np.cross(curr_axis, u_vec)

        track_polar_angle = (np.pi / 2.0) - (tilt_history_rad[i] - TRACK_TILT_OFFSET_RAD)
        ring_pts = BALL_RADIUS * (
            np.cos(track_polar_angle) * curr_axis[:, None] +
            np.sin(track_polar_angle) * (u_vec[:, None] * np.cos(theta) + v_vec[:, None] * np.sin(theta))
        )
        track_rings.append(ring_pts)
        track_y_positions.append(traj_y[i])

        # 오일 링 폭(TRACK_RING_WIDTH_INCH)만큼의 띠: 중심선 ± 폭/2 (볼 표면 호 길이 기준)
        band_edges = []
        for side in (-1.0, 1.0):
            edge_polar = track_polar_angle + side * TRACK_HALF_WIDTH_RAD
            band_edges.append(BALL_RADIUS * TRACK_BAND_LIFT * (
                np.cos(edge_polar) * curr_axis[:, None] +
                np.sin(edge_polar) * (u_vec[:, None] * np.cos(theta) + v_vec[:, None] * np.sin(theta))
            ))
        track_bands.append(band_edges)

        if len(track_rings) == 1 and p["has_thumb"] and thumb_dir is not None:
            t_center = thumb_dir * BALL_RADIUS
            first_ring_thumb_dist = np.min(np.linalg.norm(ring_pts.T - t_center, axis=1)) - 0.52 - TRACK_RING_WIDTH_INCH / 2.0

        for h_dir, h_rad in active_holes_with_rad:
            h_center = h_dir * BALL_RADIUS
            dists = np.linalg.norm(ring_pts.T - h_center, axis=1)
            min_d = np.min(dists) - h_rad - TRACK_RING_WIDTH_INCH / 2.0  # 링 띠 가장자리 ~ 홀 가장자리
            if min_d < min_hole_dist_inch:
                min_hole_dist_inch = min_d

    precession_path_pts = np.array(precession_path_pts)
    bp_cutoff_ft = breakpoint_ft if breakpoint_ft is not None else float(oil_length)
    pre_bp_rings = [r for r, y_pos in zip(track_rings, track_y_positions) if y_pos < bp_cutoff_ft]
    post_bp_rings = [r for r, y_pos in zip(track_rings, track_y_positions) if y_pos >= bp_cutoff_ft]
    pre_bp_bands = [b for b, y_pos in zip(track_bands, track_y_positions) if y_pos < bp_cutoff_ft]
    post_bp_bands = [b for b, y_pos in zip(track_bands, track_y_positions) if y_pos >= bp_cutoff_ft]

    ref_dist = first_ring_thumb_dist if p["has_thumb"] else min_hole_dist_inch
    if ref_dist <= 0.75:
        track_category = "하이 트랙 (High Track)"
        track_desc = f"표시 틸트 {display_track_tilt:.0f}° · 엄지/중지 1마디 이내 밀착"
    elif ref_dist <= 1.75:
        track_category = "미디엄 / 세미 트랙"
        track_desc = f"표시 틸트 {display_track_tilt:.0f}° · 엄지 2번째 마디 부근"
    else:
        track_category = "로우 트랙 (Low Track)"
        track_desc = f"표시 틸트 {display_track_tilt:.0f}° · 홀 외곽 적도 부근"

    activation_pct = (flare_potential_inch / max(target_flare_inch, 0.01)) * 100.0 if target_flare_inch > 0.01 else 0.0

    return {
        "u": u, "v": v, "rc_x": rc_x, "rc_y": rc_y, "rc_z": rc_z,
        "grip_center_dir": grip_center_dir, "middle_dir": middle_dir,
        "ring_dir": ring_dir, "thumb_dir": thumb_dir,
        "pin_vec": pin_vec, "pin_pos": pin_pos, "psa_pos": psa_pos,
        "pap_vec": pap_vec, "val_up_tangent": val_up_tangent,
        "bowtie_pt_vec": bowtie_pt_vec, "precession_path_pts": precession_path_pts,
        "pre_bp_rings": pre_bp_rings, "post_bp_rings": post_bp_rings,
        "pre_bp_bands": pre_bp_bands, "post_bp_bands": post_bp_bands,
        "track_y_positions": track_y_positions,
        "bp_cutoff_ft": bp_cutoff_ft, "layout_summary_str": layout_summary_str,
        "skid_end_ft": skid_end_ft, "roll_start_ft": roll_start_ft,
        "traj_x": traj_x, "traj_y": traj_y,
        "flare_potential_inch": flare_potential_inch, "activation_pct": activation_pct,
        "total_revolutions": total_revolutions, "min_hole_dist_inch": min_hole_dist_inch,
        "track_category": track_category, "track_desc": track_desc,
        "drilled_specs": drilled_specs,
        # 진단용: 레인 위치별 누적 플레어(inch) & 플레어 계수 분해
        "flare_profile_y": traj_y,
        "flare_profile_inch": [r * BALL_RADIUS for r in axis_history_rad],
        "flare_breakdown": {
            "pin_to_pap_deg": float(np.degrees(pin_to_pap_rad)),
            "pin_pap_eff": float(pin_pap_flare_eff),
            "base_layout_eff": float(base_layout_eff),
            "drill_flare_mult": float(drill_flare_mult),
            "val_flare_mult": float(val_flare_mult),
            "combined_layout_factor": float(combined_layout_factor),
            "ball_potential_inch": float(ball_potential_inch),
            "effective_flare_revs": float(effective_flare_revs),
            "target_flare_inch": float(target_flare_inch),
            "skid_end_ft": float(skid_end_ft),
            "val_early_rate": float(val_early_rate),
            "drill_timing_mult": float(drill_timing_mult),
            "rg_activation_speed": float(rg_activation_speed),
        },
    }