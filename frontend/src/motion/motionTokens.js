export const motionTokens = {
  duration: {
    instant: 0.08,
    fast: 0.16,
    normal: 0.24,
    slow: 0.34,
  },
  easing: {
    smooth: [0.22, 1, 0.36, 1],
    soft: [0.4, 0, 0.6, 1],
  },
  distance: {
    xs: 4,
    sm: 8,
    md: 16,
  },
  scale: {
    press: 0.98,
    hover: 1.015,
  },
};

export const motionSprings = {
  snappy: { type: 'spring', stiffness: 360, damping: 32 },
  gentle: { type: 'spring', stiffness: 230, damping: 28 },
};

export function motionTransition(prefersReducedMotion, spring = 'snappy') {
  return prefersReducedMotion
    ? { duration: motionTokens.duration.fast, ease: 'linear' }
    : motionSprings[spring];
}
