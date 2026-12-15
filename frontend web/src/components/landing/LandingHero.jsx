import { useRef } from 'react'
import { motion, useReducedMotion, useScroll, useTransform } from 'framer-motion'
import { Link } from 'react-router-dom'
import { ArrowRight, CheckCircle2, Leaf, PlayCircle, Sprout, Trees } from 'lucide-react'

const VEGETABLE_CROPS = [
  {
    src: '/images/farm/onion-in-soil.jpg',
    alt: 'White onions growing naturally in dark agricultural soil with green leaves',
    name: 'Onion',
    note: 'Soil cultivation',
  },
  {
    src: '/images/farm/tomato-on-plant.jpg',
    alt: 'Red ripe tomatoes growing on healthy green tomato plants',
    name: 'Tomato',
    note: 'Vine cultivation',
  },
  {
    src: '/images/farm/brinjal-cultivation.jpg',
    alt: 'Fresh purple brinjals growing on leafy field plants',
    name: 'Brinjal',
    note: 'Plant cultivation',
  },
  {
    src: '/images/farm/capsicum-on-plant.jpg',
    alt: 'Red and green capsicum growing naturally on field plants',
    name: 'Capsicum',
    note: 'Bell pepper plant',
  },
  {
    src: '/images/farm/chilli-on-plant.jpg',
    alt: 'Red and green chillies growing on healthy chilli plants',
    name: 'Chilli',
    note: 'Field plant',
  },
  {
    src: '/images/farm/cucumber-on-vine.jpg',
    alt: 'Fresh green cucumbers growing along flowering cucumber vines',
    name: 'Cucumber',
    note: 'Vine crop',
  },
]

const FRUIT_CROPS = [
  {
    src: '/images/farm/mango-orchard.jpg',
    alt: 'Ripe mangoes hanging naturally on sunlit mango orchard trees',
    name: 'Mango',
    note: 'Mango orchard',
  },
  {
    src: '/images/farm/grapes-vineyard.jpg',
    alt: 'Fresh dark grape clusters hanging from vineyard vines',
    name: 'Grapes',
    note: 'Vineyard vines',
  },
  {
    src: '/images/farm/banana-plantation.jpg',
    alt: 'Green banana bunches growing on tall banana plantation plants',
    name: 'Banana',
    note: 'Banana plantation',
  },
  {
    src: '/images/farm/pomegranate-orchard.jpg',
    alt: 'Vibrant red pomegranates growing on leafy orchard branches',
    name: 'Pomegranate',
    note: 'Orchard trees',
  },
  {
    src: '/images/farm/papaya-tree.jpg',
    alt: 'Papayas growing naturally around the trunk of a papaya tree',
    name: 'Papaya',
    note: 'Papaya tree',
  },
  {
    src: '/images/farm/orange-on-tree.jpg',
    alt: 'Ripe oranges hanging on leafy citrus orchard branches',
    name: 'Orange',
    note: 'Citrus orchard',
  },
]

function CropPhotoCard({ item, index, reduceMotion, baseDelay = 0.15 }) {
  return (
    <motion.figure
      initial={reduceMotion ? false : { opacity: 0, y: 18 }}
      whileInView={reduceMotion ? undefined : { opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.12 }}
      transition={{
        duration: 0.5,
        delay: reduceMotion ? 0 : baseDelay + index * 0.06,
        ease: [0.22, 1, 0.36, 1],
      }}
      whileHover={reduceMotion ? undefined : { y: -4 }}
      className="group m-0 flex h-full flex-col overflow-hidden rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] shadow-card transition-shadow duration-300 hover:border-emerald/35 hover:shadow-pop"
    >
      <div className="relative aspect-[4/3] w-full shrink-0 overflow-hidden bg-black/5">
        <img
          src={item.src}
          alt={item.alt}
          loading="lazy"
          className="h-full w-full object-cover transition-transform duration-500 ease-out group-hover:scale-108"
        />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-8 bg-gradient-to-t from-black/30 to-transparent" />
      </div>
      <figcaption className="flex flex-1 flex-col justify-center px-3 py-2.5">
        <div className="flex items-center gap-1.5">
          <Sprout className="h-3.5 w-3.5 shrink-0 text-emerald" />
          <span className="font-display text-xs font-bold leading-tight text-ink">{item.name}</span>
        </div>
        <span className="mt-0.5 pl-5 text-[10px] font-medium text-ink-soft">{item.note}</span>
      </figcaption>
    </motion.figure>
  )
}

export default function LandingHero() {
  const heroRef = useRef(null)
  const reduceMotion = useReducedMotion()

  const { scrollYProgress } = useScroll({
    target: heroRef,
    offset: ['start start', 'end start'],
  })

  const farmerBgParallaxY = useTransform(scrollYProgress, [0, 1], [0, 44])
  const greenhouseParallaxY = useTransform(scrollYProgress, [0, 1], [0, 18])

  return (
    <section
      ref={heroRef}
      className="landing-agri-hero relative overflow-hidden pt-28 pb-16 sm:pt-32 sm:pb-24"
    >
      {/* Complete Original Black & White Farmer Photograph Background (Farmland, Sky & Farmer) */}
      <motion.div
        initial={reduceMotion ? false : { opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 1.15, ease: 'easeOut' }}
        style={reduceMotion ? undefined : { y: farmerBgParallaxY }}
        className="landing-farmer-hero-bg"
        aria-hidden="true"
      >
        <img
          src="/images/farm/hero-farmer-bw.jpg"
          alt=""
          className="landing-farmer-hero-img"
        />
      </motion.div>
      {/* Subtle cream readability gradient on the left, keeping the farmer clearly visible */}
      <div className="landing-farmer-hero-overlay" aria-hidden="true" />

      <div className="relative z-10 mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        {/* Top Row: Left Content + Independent Modern Greenhouse Card + Open Right Space for Complete Farmer Photo */}
        <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-[470px_1fr] lg:gap-10">
          <div>
            <motion.div
              initial={reduceMotion ? false : { opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
              className="glass mb-6 inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-xs font-semibold text-agri shadow-card"
            >
              <span className="relative flex h-2 w-2">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald opacity-75" />
                <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald" />
              </span>
              Built for the everyday Indian farmer
            </motion.div>

            <motion.h1
              initial={reduceMotion ? false : { opacity: 0, y: 24 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, delay: 0.08, ease: [0.22, 1, 0.36, 1] }}
              className="max-w-xl font-display text-4xl font-extrabold leading-[1.08] tracking-tight text-ink sm:text-5xl lg:text-[3.35rem]"
            >
              AI-Powered Intelligence for <span className="gradient-text">Smarter Farming</span>
            </motion.h1>

            <motion.p
              initial={reduceMotion ? false : { opacity: 0, y: 22 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, delay: 0.16, ease: [0.22, 1, 0.36, 1] }}
              className="mt-6 max-w-xl text-base leading-relaxed text-ink-soft sm:text-lg"
            >
              Practical crop guidance from sowing to harvest and sale, designed for Indian fields, vegetables, fruit orchards, and everyday farm work.
            </motion.p>

            <motion.div
              initial={reduceMotion ? false : { opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.65, delay: 0.24, ease: [0.22, 1, 0.36, 1] }}
              className="mt-9 flex flex-col gap-4 sm:flex-row sm:items-center"
            >
              <Link
                to="/register"
                className="btn-primary group inline-flex items-center justify-center gap-2 rounded-xl px-7 py-3.5 text-sm font-semibold shadow-card transition-all duration-200 hover:scale-[1.02] active:scale-[0.98]"
              >
                Start Farming Smarter
                <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-1" />
              </Link>
              <a
                href="#modules"
                className="btn-secondary group inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-7 py-3.5 text-sm font-semibold text-ink shadow-card backdrop-blur transition-all duration-200 hover:scale-[1.02] hover:border-emerald/40 hover:text-agri active:scale-[0.98]"
              >
                <PlayCircle className="h-4 w-4 transition-transform duration-200 group-hover:scale-110" />
                Explore AI Features
              </a>
            </motion.div>

            <motion.div
              initial={reduceMotion ? false : { opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: 0.32 }}
              className="mt-8 flex flex-wrap gap-x-5 gap-y-2 text-xs font-medium text-ink-soft"
            >
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-emerald" /> Crop-to-market guidance
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-emerald" /> Local farm planning
              </span>
            </motion.div>

            <motion.figure
              initial={reduceMotion ? false : { opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.65, delay: 0.38, ease: [0.22, 1, 0.36, 1] }}
              className="landing-greenhouse-panel landing-greenhouse-panel-inline mt-7"
            >
              <motion.img
                style={reduceMotion ? undefined : { y: greenhouseParallaxY, scale: 1.04 }}
                src="/images/farm/modern-greenhouse.jpg"
                alt="Modern hydroponic glass greenhouse with organized crop rows, irrigation pipes, and natural sunlight"
                className="landing-greenhouse-bg"
              />
              <figcaption className="landing-greenhouse-caption">
                <Sprout className="h-4 w-4 text-wheat" />
                <span><strong>Protected cultivation</strong><small>Modern greenhouse crop planning</small></span>
              </figcaption>
            </motion.figure>
          </div>

          {/* Purposefully left open so the complete farmer photograph remains unobstructed. */}
          <div className="hidden min-h-[520px] lg:block" aria-hidden="true" />
        </div>

        {/* Supporting Vegetable & Fruit Cards */}
        <div className="mt-12 space-y-8">
          <div>
            <motion.div
              initial={reduceMotion ? false : { opacity: 0, y: 12 }}
              whileInView={reduceMotion ? undefined : { opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.2 }}
              transition={{ duration: 0.5 }}
              className="mb-3.5 flex items-center justify-between"
            >
              <div className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-agri">
                <Leaf className="h-4 w-4 text-emerald" />
                Vegetable Cultivation in Field & Greenhouse
              </div>
              <span className="hidden text-xs font-medium text-ink-soft sm:inline">
                Real plant & soil growth
              </span>
            </motion.div>

            <div
              className="grid grid-cols-2 gap-3.5 sm:grid-cols-3 lg:grid-cols-6"
              aria-label="Vegetable crops growing naturally on plants and in soil"
            >
              {VEGETABLE_CROPS.map((item, idx) => (
                <CropPhotoCard
                  key={item.name}
                  item={item}
                  index={idx}
                  reduceMotion={reduceMotion}
                  baseDelay={0.08}
                />
              ))}
            </div>
          </div>

          <div>
            <motion.div
              initial={reduceMotion ? false : { opacity: 0, y: 12 }}
              whileInView={reduceMotion ? undefined : { opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.2 }}
              transition={{ duration: 0.5 }}
              className="mb-3.5 flex items-center justify-between"
            >
              <div className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-agri">
                <Trees className="h-4 w-4 text-emerald" />
                Fruit Orchards & Vineyards
              </div>
              <span className="hidden text-xs font-medium text-ink-soft sm:inline">
                Natural sunlight orchard produce
              </span>
            </motion.div>

            <div
              className="grid grid-cols-2 gap-3.5 sm:grid-cols-3 lg:grid-cols-6"
              aria-label="Fruit crops growing naturally on orchard trees and vines"
            >
              {FRUIT_CROPS.map((item, idx) => (
                <CropPhotoCard
                  key={item.name}
                  item={item}
                  index={idx}
                  reduceMotion={reduceMotion}
                  baseDelay={0.14}
                />
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
