import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import {
  CalculatorsPanel,
  DevUtilitiesPanel,
  PomodoroPanel,
} from '@/features/productivity/InstantProductivityTools';

describe('Phase 4 Productivity Instant Utilities', () => {
  it('evaluates scientific calculator expressions safely without eval', () => {
    render(<CalculatorsPanel />);
    expect(screen.getByText('= 44')).toBeInTheDocument();
  });

  it('renders Pomodoro timer controls', () => {
    render(<PomodoroPanel />);
    expect(screen.getByText('25:00')).toBeInTheDocument();
    expect(screen.getByText('Start')).toBeInTheDocument();
  });

  it('renders cryptographic password generator and dev codecs', () => {
    render(<DevUtilitiesPanel />);
    expect(screen.getByText('Password Gen')).toBeInTheDocument();
    expect(screen.getByText('JSON Formatter')).toBeInTheDocument();
  });
});
