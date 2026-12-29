// @ts-expect-error Shared JSX component has no declaration file.
import SearchableSelect from '@shared/components/SearchableSelect';
import type { ReactNode } from 'react';

export interface DtSelectOption {
  value: string;
  label: string;
  group?: string;
  groupLabel?: string;
  searchText?: string;
}

export interface DtSelectProps {
  value: string;
  onChange: (value: string) => void;
  options: DtSelectOption[];
  ariaLabel: string;
  placeholder?: string;
  disabled?: boolean;
  size?: 'sm' | 'md';
  buttonClassName?: string;
  renderGroupHeaders?: boolean;
  renderOption?: (option: DtSelectOption) => ReactNode;
  renderValue?: (option: DtSelectOption) => ReactNode;
  recentsKey?: string;
}

/**
 * Typed wrapper around the shared SearchableSelect control.
 * Always portals menus so popups never clip inside scrolling workspaces.
 */
export function DtSelect({
  value,
  onChange,
  options,
  ariaLabel,
  placeholder,
  disabled = false,
  size = 'md',
  buttonClassName = 'h-8 rounded-field border border-input bg-card px-2.5 py-1.5 text-sm',
  renderGroupHeaders = false,
  renderOption,
  renderValue,
  recentsKey = '',
}: DtSelectProps) {
  return (
    <SearchableSelect
      value={value}
      onChange={onChange}
      options={options}
      ariaLabel={ariaLabel}
      placeholder={placeholder}
      disabled={disabled}
      size={size}
      buttonClassName={buttonClassName}
      renderGroupHeaders={renderGroupHeaders}
      renderOption={renderOption}
      renderValue={renderValue}
      recentsKey={recentsKey}
      menuPortal
    />
  );
}
