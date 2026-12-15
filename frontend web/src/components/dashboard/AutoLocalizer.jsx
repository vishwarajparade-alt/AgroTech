import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { useLanguage } from '../../context/LanguageContext.jsx'
import apiClient from '../../services/api.js'

const CACHE_KEY = 'agrotech_ui_translations_v1'
const ORIGINAL_TEXT = '__agrotechOriginalText'
const DEVANAGARI_DIGITS = { '०': '0', '१': '1', '२': '2', '३': '3', '४': '4', '५': '5', '६': '6', '७': '7', '८': '8', '९': '9' }
const translateDigits = (value) => value.replace(/[०-९]/g, (digit) => DEVANAGARI_DIGITS[digit])
const isEnglishInterfaceText = (value) => /[A-Za-z]/.test(value) && !/[\u0900-\u097F]/.test(value)
const skipElement = (element) => (
  !element
  || element.closest('[data-agrotech-no-translate]')
  || ['SCRIPT', 'STYLE', 'SVG', 'CODE', 'PRE', 'TEXTAREA', 'OPTION'].includes(element.tagName)
)

function getCache() {
  try { return JSON.parse(localStorage.getItem(CACHE_KEY) || '{}') } catch { return {} }
}

function saveCache(cache) {
  try { localStorage.setItem(CACHE_KEY, JSON.stringify(cache)) } catch { /* Storage is optional. */ }
}

/**
 * Translates page-specific interface copy not covered by the curated dictionary.
 * It never translates form values and normalizes all Devanagari digits back to
 * 0-9, so quantities, prices, percentages, and dates remain easy to read.
 */
export default function AutoLocalizer({ children }) {
  const containerRef = useRef(null)
  const { lang } = useLanguage()
  const { pathname } = useLocation()
  const [translating, setTranslating] = useState(false)

  useEffect(() => {
    document.documentElement.lang = lang === 'mr' ? 'mr' : lang === 'hi' ? 'hi' : 'en'
    const root = containerRef.current
    if (!root) return undefined

    const attributes = ['placeholder', 'aria-label', 'title']
    const restore = () => {
      const textWalker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
      let textNode
      while ((textNode = textWalker.nextNode())) {
        if (textNode[ORIGINAL_TEXT]) {
          textNode.nodeValue = textNode[ORIGINAL_TEXT]
          delete textNode[ORIGINAL_TEXT]
        }
      }
      root.querySelectorAll('[data-agrotech-original-placeholder], [data-agrotech-original-aria-label], [data-agrotech-original-title]').forEach((element) => {
        attributes.forEach((attribute) => {
          const key = `agrotechOriginal${attribute.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())}`
          if (element.dataset[key]) {
            element.setAttribute(attribute, element.dataset[key])
            delete element.dataset[key]
          }
        })
      })
    }

    // Return previously translated DOM nodes to their English source before
    // applying another target language (for example Marathi → Hindi).
    restore()
    if (lang === 'en') return undefined

    let cancelled = false
    const targetLanguage = lang === 'mr' ? 'Marathi' : 'Hindi'
    const cache = getCache()
    const targets = []
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    let node
    while ((node = walker.nextNode())) {
      const value = node.nodeValue?.trim()
      if (!value || !isEnglishInterfaceText(value) || skipElement(node.parentElement)) continue
      const source = node[ORIGINAL_TEXT] || value
      targets.push({ type: 'text', node, source })
    }
    root.querySelectorAll('[placeholder], [aria-label], [title]').forEach((element) => {
      if (skipElement(element)) return
      attributes.forEach((attribute) => {
        const value = element.getAttribute(attribute)?.trim()
        if (value && isEnglishInterfaceText(value)) targets.push({ type: 'attribute', element, attribute, source: value })
      })
    })

    const apply = (target, translated) => {
      if (!translated || cancelled) return
      const result = translateDigits(translated)
      if (target.type === 'text' && target.node.parentElement?.isConnected) {
        target.node[ORIGINAL_TEXT] = target.source
        target.node.nodeValue = result
      }
      if (target.type === 'attribute' && target.element.isConnected) {
        const key = `agrotechOriginal${target.attribute.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())}`
        target.element.dataset[key] = target.source
        target.element.setAttribute(target.attribute, result)
      }
    }

    const run = async () => {
      const pending = []
      targets.forEach((target) => {
        const key = `${targetLanguage}:${target.source}`
        if (cache[key]) apply(target, cache[key])
        else pending.push(target)
      })
      if (!pending.length) return
      setTranslating(true)
      for (let index = 0; index < pending.length && !cancelled; index += 18) {
        const batch = pending.slice(index, index + 18)
        try {
          const { data } = await apiClient.post('/api/translation/ui', {
            language: targetLanguage,
            texts: batch.map((target) => target.source),
          }, { timeout: 75000 })
          data.translations.forEach((translation, batchIndex) => {
            const target = batch[batchIndex]
            cache[`${targetLanguage}:${target.source}`] = translation
            apply(target, translation)
          })
          saveCache(cache)
        } catch {
          // Curated translations still render; untranslated new copy stays English if Ollama is offline.
          break
        }
      }
      if (!cancelled) setTranslating(false)
    }
    run()
    return () => { cancelled = true }
  }, [lang, pathname])

  return (
    <div ref={containerRef} className="contents">
      {children}
      {translating && <span className="sr-only" aria-live="polite">Translating page</span>}
    </div>
  )
}
