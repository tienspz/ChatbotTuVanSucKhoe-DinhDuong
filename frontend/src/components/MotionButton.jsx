import { motion, useReducedMotion } from 'motion/react';
import { motionTokens, motionTransition } from '../motion/motionTokens';

export default function MotionButton({ children, disabled = false, ...props }) {
  const reduceMotion = useReducedMotion();
  const interactive = !reduceMotion && !disabled;

  return <motion.button {...props} disabled={disabled}
    whileHover={interactive ? { scale: motionTokens.scale.hover } : undefined}
    whileTap={interactive ? { scale: motionTokens.scale.press } : undefined}
    transition={motionTransition(reduceMotion)}>
    {children}
  </motion.button>;
}
