"""
드릴 후 RG / Diff / Int Diff 계산 (관성 텐서 기반)

1) 공장 스펙(RG, Diff, Int Diff)과 코어 축(Pin=최저 RG, PSA=최고 RG)으로
   지공 전 관성 텐서를 만든다.
2) 각 지공 홀을 원통으로 보고, 평행축 정리로 텐서에서 뺀다.
3) 새 무게중심 기준으로 보정한 뒤 고유값 분해 → 드릴 후 RG 3축과 축 방향.

단위: 질량 lb, 길이 inch, 관성모멘트 lb·in²  (RG = sqrt(I / m) [inch])
"""
import numpy as np
from config_presets import BALL_RADIUS

FINGER_HOLE_RADIUS = 0.45   # 지름 0.90"
THUMB_HOLE_RADIUS = 0.52    # 지름 1.04"
OZ_PER_LB = 16.0
TOP_WEIGHT_DEPTH = 0.75     # 탑 웨이트 블록 중심의 표면 아래 깊이 (inch)


def spec_tensor(rg, diff, int_diff, mass_lb, core_rot_matrix):
    """공장 스펙 → 지공 전 관성 텐서 (공 좌표계).
    core_rot_matrix 열 = [Pin축(최저 RG), PSA축(최고 RG), 중간 RG축]"""
    rg_min = rg
    rg_max = rg + diff
    rg_int = rg_max - int_diff
    I_core = mass_lb * np.diag([rg_min**2, rg_max**2, rg_int**2])
    return core_rot_matrix @ I_core @ core_rot_matrix.T


def hole_inertia(hole_dir, radius, depth, density, ball_r=BALL_RADIUS):
    """표면 hole_dir 방향에서 중심을 향해 뚫은 원통 홀의 (질량, 1차 모멘트, 원점 기준 텐서)."""
    n = hole_dir / np.linalg.norm(hole_dir)
    mass = density * np.pi * radius**2 * depth
    center = n * (ball_r - depth / 2.0)  # 표면 곡률은 무시

    I_axial = 0.5 * mass * radius**2
    I_trans = mass * (3.0 * radius**2 + depth**2) / 12.0
    I_cm = I_trans * np.eye(3) + (I_axial - I_trans) * np.outer(n, n)
    I_origin = I_cm + mass * (np.dot(center, center) * np.eye(3) - np.outer(center, center))
    return mass, mass * center, I_origin


def _align(vec, ref):
    return vec if np.dot(vec, ref) >= 0 else -vec


def _arc_inch(a, b, ball_r=BALL_RADIUS):
    return float(np.arccos(np.clip(abs(np.dot(a, b)), -1.0, 1.0)) * ball_r)


def compute_drilled_specs(rg, diff, int_diff, core_rot_matrix, holes,
                          ball_weight_lb=15.0, top_weight_oz=2.5,
                          cg_dir=np.array([0.0, -1.0, 0.0]), ball_r=BALL_RADIUS):
    """
    holes: [(방향 단위벡터, 반지름 inch, 깊이 inch), ...]
    top_weight_oz: 지공 전 탑 웨이트 (CG 방향). 공장 스펙(RG/Diff)은 탑 웨이트가 없는
                   코어 설계값으로 보고, 실제 미지공 볼에는 CG 쪽 표면 근처에
                   이 질량이 더 붙어 있다고 가정 → 지공하면 대부분 다시 빠져나감
    """
    M = float(ball_weight_lb)
    volume = 4.0 / 3.0 * np.pi * ball_r**3
    density = M / volume  # 외피/필러 평균 밀도 근사 (15lb ≈ 0.045 lb/in³)

    I = spec_tensor(rg, diff, int_diff, M, core_rot_matrix)

    # 탑 웨이트 블록: 표면에서 TOP_WEIGHT_DEPTH 안쪽의 점질량으로 근사
    cg_unit = cg_dir / np.linalg.norm(cg_dir)
    m_tw = top_weight_oz / OZ_PER_LB
    c_tw = cg_unit * (ball_r - TOP_WEIGHT_DEPTH)
    I = I + m_tw * (np.dot(c_tw, c_tw) * np.eye(3) - np.outer(c_tw, c_tw))
    M = M + m_tw
    first_moment = m_tw * c_tw
    removed_mass = 0.0
    for h_dir, h_rad, h_depth in holes:
        if h_depth <= 0:
            continue
        m_h, s_h, I_h = hole_inertia(h_dir, h_rad, h_depth, density, ball_r)
        I = I - I_h
        removed_mass += m_h
        first_moment = first_moment - s_h

    M_drilled = M - removed_mass
    g = first_moment / M_drilled  # 드릴 후 무게중심 오프셋 (inch)
    I_cm = I - M_drilled * (np.dot(g, g) * np.eye(3) - np.outer(g, g))

    eigvals, eigvecs = np.linalg.eigh(I_cm)  # 오름차순: 최저, 중간, 최고
    rgs = np.sqrt(np.maximum(eigvals, 0.0) / M_drilled)
    rg_min_d, rg_int_d, rg_max_d = rgs

    pin_old = core_rot_matrix[:, 0]
    psa_old = core_rot_matrix[:, 1]
    pin_new = _align(eigvecs[:, 0], pin_old)
    psa_new = _align(eigvecs[:, 2], psa_old)

    # 정적 밸런스 (표면 등가 무게, oz): + 탑(CG쪽) / + 우측(+X, PAP쪽) / + 핑거(+Z)
    def surface_oz(axis):
        return float(M_drilled * np.dot(g, axis) / ball_r * OZ_PER_LB)

    return {
        "factory_rg": float(rg), "factory_diff": float(diff), "factory_int_diff": float(int_diff),
        "rg": float(rg_min_d),
        "diff": float(rg_max_d - rg_min_d),
        "int_diff": float(rg_max_d - rg_int_d),
        "rg_max": float(rg_max_d), "rg_int": float(rg_int_d),
        "pin_vec": pin_new, "psa_vec": psa_new,
        "pin_shift_inch": _arc_inch(pin_new, pin_old, ball_r),
        "psa_shift_inch": _arc_inch(psa_new, psa_old, ball_r),
        "ball_weight_lb": M, "drilled_weight_lb": float(M_drilled),
        "removed_oz": float(removed_mass * OZ_PER_LB),
        "top_weight_oz": surface_oz(cg_unit),
        "side_weight_oz": surface_oz(np.array([1.0, 0.0, 0.0])),
        "finger_weight_oz": surface_oz(np.array([0.0, 0.0, 1.0])),
    }
