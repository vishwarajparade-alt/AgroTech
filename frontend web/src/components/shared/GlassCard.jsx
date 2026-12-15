export default function GlassCard({ children, className = '', gradient = false, as: Tag = 'div', ...rest }) {
  return (
    <Tag className={`${gradient ? 'gradient-border' : ''} glass rounded-[18px] shadow-card ${className}`} {...rest}>
      {children}
    </Tag>
  )
}
