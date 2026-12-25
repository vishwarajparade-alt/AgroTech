import { useRef } from 'react'

export default function OtpDigitInput({ value = '', onChange, idPrefix = 'otp-digit' }) {
  const inputsRef = useRef([])
  const digits = Array.from({ length: 6 }, (_, i) => value[i] || '')

  const updateAt = (index, rawChar) => {
    const clean = rawChar.replace(/\D/g, '')
    if (clean.length > 1) {
      // Full OTP pasted into a single box
      const next = clean.slice(0, 6)
      onChange(next)
      const focusIdx = Math.min(5, next.length - 1)
      inputsRef.current[focusIdx]?.focus()
      return
    }
    const nextArr = [...digits]
    nextArr[index] = clean
    const joined = nextArr.join('')
    onChange(joined)
    if (clean && index < 5) {
      inputsRef.current[index + 1]?.focus()
    }
  }

  const handleKeyDown = (index, e) => {
    if (e.key === 'Backspace' && !digits[index] && index > 0) {
      inputsRef.current[index - 1]?.focus()
    } else if (e.key === 'ArrowLeft' && index > 0) {
      e.preventDefault()
      inputsRef.current[index - 1]?.focus()
    } else if (e.key === 'ArrowRight' && index < 5) {
      e.preventDefault()
      inputsRef.current[index + 1]?.focus()
    }
  }

  const handlePaste = (e) => {
    const pasted = (e.clipboardData?.getData('text') || '').replace(/\D/g, '').slice(0, 6)
    if (!pasted) return
    e.preventDefault()
    onChange(pasted)
    const focusIdx = Math.min(5, Math.max(0, pasted.length - 1))
    inputsRef.current[focusIdx]?.focus()
  }

  return (
    <div className="grid grid-cols-6 gap-2 sm:gap-2.5" onPaste={handlePaste}>
      {digits.map((digit, idx) => (
        <input
          key={idx}
          ref={(el) => { inputsRef.current[idx] = el }}
          id={`${idPrefix}-${idx}`}
          type="text"
          inputMode="numeric"
          autoComplete={idx === 0 ? 'one-time-code' : 'off'}
          maxLength={6}
          aria-label={`OTP digit ${idx + 1}`}
          value={digit}
          onChange={(e) => updateAt(idx, e.target.value)}
          onKeyDown={(e) => handleKeyDown(idx, e)}
          onFocus={(e) => e.target.select()}
          className="h-12 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] text-center font-display text-lg font-bold text-ink shadow-sm transition-colors focus:border-[var(--app-accent)] focus:outline-none focus:ring-2 focus:ring-[var(--app-accent)]/25 sm:h-13 sm:text-xl"
        />
      ))}
    </div>
  )
}
