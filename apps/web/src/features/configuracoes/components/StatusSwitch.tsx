import "./statusSwitch.css";

export function StatusSwitch({
  active,
  disabled,
  label,
  onChange,
  testId,
}: {
  active: boolean;
  disabled?: boolean;
  label: string;
  onChange: () => void;
  testId?: string;
}) {
  return (
    <label className="config-status-switch">
      <input
        type="checkbox"
        role="switch"
        aria-label={label}
        checked={active}
        disabled={disabled}
        onChange={onChange}
        data-testid={testId}
      />
      <span aria-hidden="true">{active ? "Ativo" : "Inativo"}</span>
    </label>
  );
}
