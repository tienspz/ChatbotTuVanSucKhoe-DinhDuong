import { motion, useReducedMotion } from 'motion/react';
import { motionTokens, motionTransition } from '../motion/motionTokens';

export default function LoadingMessage({ longWait }) {
  const reduceMotion = useReducedMotion();
  const transition = motionTransition(reduceMotion);
  return <motion.div className="loading-message" role="status"
    initial={{ opacity: 0, y: reduceMotion ? 0 : motionTokens.distance.xs }}
    animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 0 }} transition={transition}>
    <motion.span className="loading-dot" aria-hidden="true"
      animate={reduceMotion ? { opacity: 1 } : { opacity: [0.5, 1, 0.5], scale: [0.92, 1, 0.92] }}
      transition={reduceMotion ? { duration: motionTokens.duration.fast } : { duration: motionTokens.duration.slow, repeat: Infinity, ease: motionTokens.easing.soft }} />
    {longWait ? 'Đang xử lý, vui lòng chờ thêm một chút…' : 'Đang tra cứu thông tin dinh dưỡng…'}
  </motion.div>;
}
