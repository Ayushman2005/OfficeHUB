import { useEffect, useMemo, useState } from 'react';
import { Copy, Pause, Play, RefreshCw, RotateCcw } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/Button';
import { Badge, Card, ProgressBar } from '@/components/ui/Primitives';
import type { ToolDefinition } from '@/types';

/** Safe recursive-descent math expression evaluator (no eval/Function). */
function evaluateMathExpression(expr: string): number {
  const tokens: string[] = [];
  const src = expr.replace(/\s+/g, '').toLowerCase();
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    if ('+-*/^(),'.includes(ch)) {
      tokens.push(ch);
      i++;
    } else if ((ch >= '0' && ch <= '9') || ch === '.') {
      let j = i;
      while (j < src.length && ((src[j] >= '0' && src[j] <= '9') || src[j] === '.')) j++;
      tokens.push(src.slice(i, j));
      i = j;
    } else if (ch >= 'a' && ch <= 'z') {
      let j = i;
      while (j < src.length && src[j] >= 'a' && src[j] <= 'z') j++;
      tokens.push(src.slice(i, j));
      i = j;
    } else {
      throw new Error(`Unexpected character '${ch}'`);
    }
  }

  let pos = 0;
  const peek = () => tokens[pos];
  const consume = () => tokens[pos++];

  const parseExpr = (): number => {
    let val = parseTerm();
    while (peek() === '+' || peek() === '-') {
      const op = consume();
      const rhs = parseTerm();
      val = op === '+' ? val + rhs : val - rhs;
    }
    return val;
  };

  const parseTerm = (): number => {
    let val = parsePower();
    while (peek() === '*' || peek() === '/') {
      const op = consume();
      const rhs = parsePower();
      if (op === '/' && rhs === 0) throw new Error('Division by zero');
      val = op === '*' ? val * rhs : val / rhs;
    }
    return val;
  };

  const parsePower = (): number => {
    const base = parseUnary();
    if (peek() === '^') {
      consume();
      return Math.pow(base, parsePower());
    }
    return base;
  };

  const parseUnary = (): number => {
    if (peek() === '-') {
      consume();
      return -parseUnary();
    }
    if (peek() === '+') {
      consume();
      return parseUnary();
    }
    return parsePrimary();
  };

  const parsePrimary = (): number => {
    const tok = consume();
    if (!tok) throw new Error('Unexpected end of expression');
    if (tok === '(') {
      const inner = parseExpr();
      if (consume() !== ')') throw new Error('Missing closing parenthesis');
      return inner;
    }
    if (tok === 'pi') return Math.PI;
    if (tok === 'e') return Math.E;
    if (/^[0-9.]+$/.test(tok)) return Number(tok);
    if (peek() === '(') {
      consume();
      const arg = parseExpr();
      if (consume() !== ')') throw new Error('Missing )');
      if (tok === 'sin') return Math.sin(arg);
      if (tok === 'cos') return Math.cos(arg);
      if (tok === 'tan') return Math.tan(arg);
      if (tok === 'sqrt') return Math.sqrt(arg);
      if (tok === 'log') return Math.log10(arg);
      if (tok === 'ln') return Math.log(arg);
      if (tok === 'abs') return Math.abs(arg);
    }
    throw new Error(`Unknown token '${tok}'`);
  };

  const result = parseExpr();
  if (pos < tokens.length) throw new Error('Unexpected trailing tokens');
  return result;
}

export function PomodoroPanel() {
  const [mode, setMode] = useState<'focus' | 'short' | 'long'>('focus');
  const [durations, setDurations] = useState({ focus: 25, short: 5, long: 15 });
  const [secondsLeft, setSecondsLeft] = useState(25 * 60);
  const [running, setRunning] = useState(false);
  const [completed, setCompleted] = useState(0);

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          setRunning(false);
          if (mode === 'focus') setCompleted((c) => c + 1);
          toast.success(`${mode === 'focus' ? 'Focus session' : 'Break'} complete!`);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [running, mode]);

  const switchMode = (next: 'focus' | 'short' | 'long') => {
    setRunning(false);
    setMode(next);
    setSecondsLeft(durations[next] * 60);
  };

  const totalSecs = durations[mode] * 60;
  const pct = totalSecs ? Math.round(((totalSecs - secondsLeft) / totalSecs) * 100) : 0;
  const mins = String(Math.floor(secondsLeft / 60)).padStart(2, '0');
  const secs = String(secondsLeft % 60).padStart(2, '0');

  return (
    <Card className="mx-auto max-w-xl space-y-6 text-center">
      <div className="flex flex-wrap justify-center gap-2">
        {(
          [
            ['focus', 'Focus'],
            ['short', 'Short Break'],
            ['long', 'Long Break'],
          ] as const
        ).map(([k, label]) => (
          <Button key={k} size="sm" variant={mode === k ? 'primary' : 'secondary'} onClick={() => switchMode(k)}>
            {label} ({durations[k]}m)
          </Button>
        ))}
      </div>

      <div className="py-4 font-mono text-5xl font-bold tracking-tight text-zinc-950 sm:text-6xl dark:text-white">
        {mins}:{secs}
      </div>

      <ProgressBar value={pct} />

      <div className="flex justify-center gap-3">
        <Button onClick={() => setRunning(!running)}>
          {running ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
          {running ? 'Pause' : 'Start'}
        </Button>
        <Button variant="secondary" onClick={() => switchMode(mode)}>
          <RotateCcw className="h-4 w-4" /> Reset
        </Button>
      </div>

      <div className="flex flex-wrap items-center justify-center gap-4 text-xs text-zinc-500">
        <span>Completed Focus Sessions: <strong>{completed}</strong></span>
        <label className="flex items-center gap-1.5">
          Focus mins:
          <input
            type="number"
            min={1}
            max={90}
            value={durations.focus}
            onChange={(e) => {
              const parsed = Number.parseInt(e.target.value, 10);
              const v = Number.isFinite(parsed) ? Math.max(1, Math.min(180, parsed)) : 1;
              setDurations((d) => ({ ...d, focus: v }));
              if (mode === 'focus' && !running) setSecondsLeft(v * 60);
            }}
            className="h-7 w-14 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 text-center"
          />
        </label>
      </div>
    </Card>
  );
}

export function CalculatorsPanel() {
  const [tab, setTab] = useState<'sci' | 'emi' | 'pct' | 'age' | 'date' | 'unit'>('sci');

  // Scientific
  const [expr, setExpr] = useState('sqrt(144) + 2^5');
  const sciResult = useMemo(() => {
    try {
      return String(Number(evaluateMathExpression(expr).toFixed(8)));
    } catch (e) {
      return e instanceof Error ? e.message : 'Invalid expression';
    }
  }, [expr]);

  // EMI
  const [principal, setPrincipal] = useState(25000);
  const [rate, setRate] = useState(7.5);
  const [months, setMonths] = useState(36);
  const emiStats = useMemo(() => {
    if (
      !Number.isFinite(principal) ||
      !Number.isFinite(rate) ||
      !Number.isFinite(months) ||
      principal <= 0 ||
      months <= 0 ||
      rate < 0
    ) {
      return { emi: 0, total: 0, interest: 0 };
    }
    const r = rate / 12 / 100;
    if (r === 0) {
      const emi = principal / months;
      return { emi, total: principal, interest: 0 };
    }
    const factor = Math.pow(1 + r, months);
    const emi = (principal * r * factor) / (factor - 1);
    const total = emi * months;
    return { emi, total, interest: total - principal };
  }, [principal, rate, months]);

  // Percentage
  const [pctA, setPctA] = useState(15);
  const [pctB, setPctB] = useState(240);

  // Age & Date diff
  const [dob, setDob] = useState('1996-06-15');
  const [date1, setDate1] = useState('2026-01-01');
  const [date2, setDate2] = useState('2026-12-31');

  const ageInfo = useMemo(() => {
    const birth = new Date(`${dob}T00:00:00`);
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    if (Number.isNaN(birth.getTime())) return 'Select a valid birth date';
    if (birth > today) return 'Birth date cannot be in the future';
    let years = today.getFullYear() - birth.getFullYear();
    let m = today.getMonth() - birth.getMonth();
    let d = today.getDate() - birth.getDate();
    if (d < 0) {
      m--;
      const daysInPrevMonth = new Date(today.getFullYear(), today.getMonth(), 0).getDate();
      d += daysInPrevMonth;
    }
    if (m < 0) {
      years--;
      m += 12;
    }
    return `${years} years, ${m} months, ${d} days`;
  }, [dob]);

  const dateDiffInfo = useMemo(() => {
    const d1 = new Date(date1);
    const d2 = new Date(date2);
    if (Number.isNaN(d1.getTime()) || Number.isNaN(d2.getTime())) return 'Invalid dates';
    const diffMs = Math.abs(d2.getTime() - d1.getTime());
    const days = Math.round(diffMs / 86_400_000);
    return `${days} days (${(days / 7).toFixed(1)} weeks · ${days * 24} hours)`;
  }, [date1, date2]);

  // Unit converter
  const [unitGroup, setUnitGroup] = useState<'length' | 'weight' | 'temp' | 'data'>('length');
  const [unitVal, setUnitVal] = useState(10);
  const [fromUnit, setFromUnit] = useState('km');
  const [toUnit, setToUnit] = useState('mi');

  const unitResult = useMemo(() => {
    const factors: Record<string, Record<string, number>> = {
      length: { m: 1, km: 1000, cm: 0.01, mm: 0.001, mi: 1609.344, ft: 0.3048, in: 0.0254 },
      weight: { kg: 1, g: 0.001, lb: 0.45359237, oz: 0.0283495 },
      data: { B: 1, KB: 1024, MB: 1048576, GB: 1073741824, TB: 1099511627776 },
    };
    if (unitGroup === 'temp') {
      let c = unitVal;
      if (fromUnit === 'F') c = ((unitVal - 32) * 5) / 9;
      else if (fromUnit === 'K') c = unitVal - 273.15;
      if (toUnit === 'F') return ((c * 9) / 5 + 32).toFixed(2);
      if (toUnit === 'K') return (c + 273.15).toFixed(2);
      return c.toFixed(2);
    }
    const tbl = factors[unitGroup];
    if (!tbl[fromUnit] || !tbl[toUnit]) return '—';
    return ((unitVal * tbl[fromUnit]) / tbl[toUnit]).toFixed(4);
  }, [unitGroup, unitVal, fromUnit, toUnit]);

  const unitChoices: Record<string, string[]> = {
    length: ['km', 'm', 'cm', 'mi', 'ft', 'in'],
    weight: ['kg', 'g', 'lb', 'oz'],
    temp: ['C', 'F', 'K'],
    data: ['B', 'KB', 'MB', 'GB', 'TB'],
  };

  return (
    <Card className="space-y-5">
      <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
        {(
          [
            ['sci', 'Scientific'],
            ['emi', 'EMI Loan'],
            ['pct', 'Percentage'],
            ['age', 'Age'],
            ['date', 'Date Difference'],
            ['unit', 'Unit Converter'],
          ] as const
        ).map(([k, label]) => (
          <Button key={k} size="sm" variant={tab === k ? 'primary' : 'secondary'} onClick={() => setTab(k)} className="shrink-0">
            {label}
          </Button>
        ))}
      </div>

      {tab === 'sci' && (
        <div className="space-y-3">
          <input
            value={expr}
            onChange={(e) => setExpr(e.target.value)}
            placeholder="e.g. (12 * 4) + sin(pi / 2) + sqrt(81)"
            className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 font-mono text-base sm:text-sm"
          />
          <div className="rounded-xl bg-[var(--bg-muted)] p-4 font-mono text-xl font-bold text-zinc-950 dark:text-white">
            = {sciResult}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {['+', '-', '*', '/', '^', 'sqrt(', 'sin(', 'cos(', 'log(', 'pi', '(', ')'].map((tok) => (
              <button
                key={tok}
                type="button"
                onClick={() => setExpr((e) => e + tok)}
                className="min-h-[36px] min-w-[36px] rounded-lg border border-[var(--border-subtle)] px-2.5 py-1 font-mono text-xs hover:bg-[var(--bg-muted)]"
              >
                {tok}
              </button>
            ))}
          </div>
        </div>
      )}

      {tab === 'emi' && (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Principal Amount</label>
              <input
                type="number"
                value={principal}
                onChange={(e) => setPrincipal(Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Annual Rate (%)</label>
              <input
                type="number"
                step="0.1"
                value={rate}
                onChange={(e) => setRate(Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Tenure (Months)</label>
              <input
                type="number"
                value={months}
                onChange={(e) => setMonths(Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
          <div className="grid gap-3 rounded-xl bg-[var(--bg-muted)] p-4 text-center sm:grid-cols-3">
            <div>
              <div className="text-xs text-zinc-500">Monthly EMI</div>
              <div className="text-lg font-bold text-zinc-950 dark:text-white">{emiStats.emi.toFixed(2)}</div>
            </div>
            <div>
              <div className="text-xs text-zinc-500">Total Interest</div>
              <div className="text-lg font-bold">{emiStats.interest.toFixed(2)}</div>
            </div>
            <div>
              <div className="text-xs text-zinc-500">Total Payment</div>
              <div className="text-lg font-bold">{emiStats.total.toFixed(2)}</div>
            </div>
          </div>
        </div>
      )}

      {tab === 'pct' && (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              type="number"
              value={pctA}
              onChange={(e) => setPctA(Number(e.target.value))}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <input
              type="number"
              value={pctB}
              onChange={(e) => setPctB(Number(e.target.value))}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
          </div>
          <div className="space-y-1 rounded-xl bg-[var(--bg-muted)] p-4 text-sm">
            <div>{pctA}% of {pctB} = <strong>{((pctA / 100) * pctB).toFixed(2)}</strong></div>
            <div>{pctA} is <strong>{pctB ? ((pctA / pctB) * 100).toFixed(2) : 0}%</strong> of {pctB}</div>
            <div>% change from {pctA} to {pctB} = <strong>{pctA ? (((pctB - pctA) / pctA) * 100).toFixed(2) : 0}%</strong></div>
          </div>
        </div>
      )}

      {tab === 'age' && (
        <div className="space-y-3">
          <input
            type="date"
            value={dob}
            onChange={(e) => setDob(e.target.value)}
            className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
          />
          <div className="rounded-xl bg-[var(--bg-muted)] p-4 text-base font-semibold">{ageInfo}</div>
        </div>
      )}

      {tab === 'date' && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-3">
            <input
              type="date"
              value={date1}
              onChange={(e) => setDate1(e.target.value)}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <input
              type="date"
              value={date2}
              onChange={(e) => setDate2(e.target.value)}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
          </div>
          <div className="rounded-xl bg-[var(--bg-muted)] p-4 text-base font-semibold">{dateDiffInfo}</div>
        </div>
      )}

      {tab === 'unit' && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            {(['length', 'weight', 'temp', 'data'] as const).map((g) => (
              <Button
                key={g}
                size="sm"
                variant={unitGroup === g ? 'primary' : 'secondary'}
                onClick={() => {
                  setUnitGroup(g);
                  setFromUnit(unitChoices[g][0]);
                  setToUnit(unitChoices[g][1]);
                }}
              >
                {g.toUpperCase()}
              </Button>
            ))}
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <input
              type="number"
              value={unitVal}
              onChange={(e) => setUnitVal(Number(e.target.value))}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <select
              value={fromUnit}
              onChange={(e) => setFromUnit(e.target.value)}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              {unitChoices[unitGroup].map((u) => (
                <option key={u} value={u}>{u}</option>
              ))}
            </select>
            <select
              value={toUnit}
              onChange={(e) => setToUnit(e.target.value)}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              {unitChoices[unitGroup].map((u) => (
                <option key={u} value={u}>{u}</option>
              ))}
            </select>
          </div>
          <div className="rounded-xl bg-[var(--bg-muted)] p-4 font-mono text-lg font-bold">
            {unitVal} {fromUnit} = {unitResult} {toUnit}
          </div>
        </div>
      )}
    </Card>
  );
}

export function DevUtilitiesPanel() {
  const [tab, setTab] = useState<'password' | 'uuid' | 'json' | 'url' | 'base64' | 'clipboard'>('password');

  // Password
  const [pwLen, setPwLen] = useState(18);
  const [pwSymbols, setPwSymbols] = useState(true);
  const [password, setPassword] = useState('');

  const genPassword = () => {
    const base = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789' + (pwSymbols ? '!@#$%^&*_-+=' : '');
    const arr = new Uint32Array(pwLen);
    crypto.getRandomValues(arr);
    setPassword(Array.from(arr, (n) => base[n % base.length]).join(''));
  };

  useEffect(() => {
    genPassword();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pwLen, pwSymbols]);

  // UUID
  const [uuids, setUuids] = useState<string[]>([crypto.randomUUID()]);
  const genUuids = (n = 5) => setUuids(Array.from({ length: n }, () => crypto.randomUUID()));

  // Codecs
  const [rawInput, setRawInput] = useState('{"hello":"officehub","features":["pdf","ai"]}');
  const [codecOutput, setCodecOutput] = useState('');
  const [clipPad, setClipPad] = useState<string[]>(['Quick meeting link', 'support@officehub.local']);
  const [newClip, setNewClip] = useState('');

  const runJson = (pretty: boolean) => {
    try {
      const parsed = JSON.parse(rawInput);
      setCodecOutput(JSON.stringify(parsed, null, pretty ? 2 : 0));
    } catch (e) {
      setCodecOutput(e instanceof Error ? e.message : 'Invalid JSON');
    }
  };

  const runBase64 = (encode: boolean) => {
    try {
      if (encode) {
        const bytes = new TextEncoder().encode(rawInput);
        let binary = '';
        for (let i = 0; i < bytes.length; i += 0x8000) {
          binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        }
        setCodecOutput(btoa(binary));
      } else {
        const bin = atob(rawInput.trim());
        const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
        setCodecOutput(new TextDecoder().decode(bytes));
      }
    } catch {
      setCodecOutput('Invalid Base64 input');
    }
  };

  const runUrlDecode = () => {
    try {
      setCodecOutput(decodeURIComponent(rawInput));
    } catch {
      setCodecOutput('Invalid URL-encoded input');
    }
  };

  return (
    <Card className="space-y-5">
      <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
        {(
          [
            ['password', 'Password Gen'],
            ['uuid', 'UUID Gen'],
            ['json', 'JSON Formatter'],
            ['url', 'URL Codec'],
            ['base64', 'Base64 Codec'],
            ['clipboard', 'Clipboard Pad'],
          ] as const
        ).map(([k, label]) => (
          <Button key={k} size="sm" variant={tab === k ? 'primary' : 'secondary'} onClick={() => setTab(k)} className="shrink-0">
            {label}
          </Button>
        ))}
      </div>

      {tab === 'password' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-4">
            <label className="text-xs font-medium">Length ({pwLen})</label>
            <input type="range" min={8} max={64} value={pwLen} onChange={(e) => setPwLen(Number(e.target.value))} />
            <label className="flex items-center gap-1.5 text-xs">
              <input type="checkbox" checked={pwSymbols} onChange={(e) => setPwSymbols(e.target.checked)} />
              Include symbols
            </label>
          </div>
          <div className="flex items-center gap-2 rounded-xl bg-[var(--bg-muted)] p-3 font-mono text-sm">
            <span className="flex-1 break-all">{password}</span>
            <Button size="sm" variant="secondary" onClick={genPassword}>
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
            <Button
              size="sm"
              onClick={() => {
                navigator.clipboard.writeText(password);
                toast.success('Copied password');
              }}
            >
              <Copy className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      )}

      {tab === 'uuid' && (
        <div className="space-y-3">
          <div className="flex gap-2">
            <Button size="sm" onClick={() => genUuids(1)}>Generate 1</Button>
            <Button size="sm" variant="secondary" onClick={() => genUuids(5)}>Generate 5</Button>
          </div>
          <pre className="rounded-xl bg-zinc-950 p-3 font-mono text-xs text-zinc-100">{uuids.join('\n')}</pre>
        </div>
      )}

      {(tab === 'json' || tab === 'url' || tab === 'base64') && (
        <div className="space-y-3">
          <textarea
            rows={5}
            value={rawInput}
            onChange={(e) => setRawInput(e.target.value)}
            className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-xs"
          />
          <div className="flex flex-wrap gap-2">
            {tab === 'json' && (
              <>
                <Button size="sm" onClick={() => runJson(true)}>Beautify JSON</Button>
                <Button size="sm" variant="secondary" onClick={() => runJson(false)}>Minify JSON</Button>
              </>
            )}
            {tab === 'url' && (
              <>
                <Button size="sm" onClick={() => setCodecOutput(encodeURIComponent(rawInput))}>URL Encode</Button>
                <Button size="sm" variant="secondary" onClick={runUrlDecode}>URL Decode</Button>
              </>
            )}
            {tab === 'base64' && (
              <>
                <Button size="sm" onClick={() => runBase64(true)}>Base64 Encode</Button>
                <Button size="sm" variant="secondary" onClick={() => runBase64(false)}>Base64 Decode</Button>
              </>
            )}
          </div>
          {codecOutput && (
            <pre className="max-h-60 overflow-auto rounded-xl bg-zinc-950 p-3 font-mono text-xs text-zinc-100">
              {codecOutput}
            </pre>
          )}
        </div>
      )}

      {tab === 'clipboard' && (
        <div className="space-y-3">
          <div className="flex gap-2">
            <input
              value={newClip}
              onChange={(e) => setNewClip(e.target.value)}
              placeholder="Save snippet to quick clipboard pad..."
              className="h-10 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <Button
              size="sm"
              onClick={() => {
                if (newClip.trim()) {
                  setClipPad([newClip.trim(), ...clipPad]);
                  setNewClip('');
                }
              }}
            >
              Add
            </Button>
          </div>
          <div className="space-y-2">
            {clipPad.map((item, idx) => (
              <div key={idx} className="flex items-center justify-between rounded-xl bg-[var(--bg-muted)] px-3 py-2 text-xs">
                <span className="truncate">{item}</span>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    navigator.clipboard.writeText(item);
                    toast.success('Copied to clipboard');
                  }}
                >
                  <Copy className="h-3.5 w-3.5" />
                </Button>
              </div>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}

export function InstantProductivityPage({ tool }: { tool: ToolDefinition }) {
  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-bold tracking-tight sm:text-2xl">{tool.name}</h1>
          <Badge tone="emerald">Browser Instant</Badge>
        </div>
        <p className="mt-1 text-sm text-zinc-500">{tool.description}</p>
      </div>

      {tool.slug === 'pomodoro' && <PomodoroPanel />}
      {tool.slug === 'calculators' && <CalculatorsPanel />}
      {tool.slug === 'dev-utilities' && <DevUtilitiesPanel />}
    </div>
  );
}
