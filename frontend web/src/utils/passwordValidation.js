export const PASSWORD_MIN_LENGTH = 5
export const PASSWORD_MAX_LENGTH = 64

export const PASSWORD_HELPER_TEXT =
  'At least 5 characters, including 1 letter (A–Z or a–z) and 1 number (0–9). Special symbols are optional.'

export function validatePasswordRule(value) {
  const pw = String(value || '')
  if (pw.length < PASSWORD_MIN_LENGTH) {
    return `Password must be at least ${PASSWORD_MIN_LENGTH} characters long`
  }
  if (pw.length > PASSWORD_MAX_LENGTH) {
    return `Password cannot be longer than ${PASSWORD_MAX_LENGTH} characters`
  }
  if (!/[A-Za-z]/.test(pw)) {
    return 'Include at least one letter (A–Z or a–z)'
  }
  if (!/[0-9]/.test(pw)) {
    return 'Include at least one numeric digit (0–9)'
  }
  return true
}

export const PASSWORD_FORM_RULES = {
  required: 'Password is required',
  validate: validatePasswordRule,
}
