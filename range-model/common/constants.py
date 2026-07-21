"""Physical constants. SI units throughout: kg, m, s, W, J, rad, K."""

RHO_AIR_KG_M3: float = 1.225  # sea-level air density
G_M_S2: float = 9.80665  # standard gravity

# Reference conditions for the synthetic generator's temperature-dependent
# effects (pack capacity fade, resistive loss). Not used by the fittable
# physics baseline, which assumes constant efficiency/capacity by design —
# that gap is exactly the residual the ML model must learn.
T_REF_K: float = 298.15  # 25 C
