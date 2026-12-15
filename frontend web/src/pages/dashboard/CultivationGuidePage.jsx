import { motion, useReducedMotion } from 'framer-motion'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import CropKnowledgeBrowser from '../../components/dashboard/CropKnowledgeBrowser.jsx'

export default function CultivationGuidePage() {
  const reduceMotion = useReducedMotion()

  return (
    <motion.div
      initial={reduceMotion ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.32, ease: 'easeOut' }}
    >
      <SectionHeader
        eyebrow="Crop knowledge library"
        title="Complete Crop Cultivation Guide"
        description="Browse field crops, vegetables, and fruits. Choose a crop to open its complete growing guide, from soil preparation to harvest and storage."
      />
      <CropKnowledgeBrowser />
    </motion.div>
  )
}
