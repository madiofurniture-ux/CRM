import Button from "@/components/ui/Button";

/** Token-driven primary action button. Kept for existing imports; the look lives in components/ui/Button.jsx. */
export default function PrimaryButton({ children, className = "", ...props }) {
  return <Button variant="primary" size="md" className={className} {...props}>{children}</Button>;
}
