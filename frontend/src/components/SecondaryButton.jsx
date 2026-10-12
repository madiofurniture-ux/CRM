import Button from "@/components/ui/Button";

/** Token-driven secondary/outline button, companion to PrimaryButton (the look lives in components/ui/Button.jsx). */
export default function SecondaryButton({ children, className = "", ...props }) {
  return <Button variant="secondary" size="md" className={className} {...props}>{children}</Button>;
}
