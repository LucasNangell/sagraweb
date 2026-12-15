import { Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import type {
  AnaliseLabEdge,
  AnaliseLabMark,
  AnaliseLabMarkCor,
  UpdateAnaliseLabMarkPayload,
} from "@/api/analiseLab";

import { AnaliseLabColorSwatches } from "./AnaliseLabColorSwatches";
import {
  EDGE_OPTIONS,
  EDGE_OPTIONS_SANGRIA,
  labelEdge,
  labelTipo,
} from "./analiseLabLabels";
import { parsePageSpec, validatePageSpec } from "./analiseLabPageSpec";

const inputClass =
  "h-7 rounded border border-sagra-border bg-white px-1.5 text-xs";

export type MarkSaveState = "idle" | "saving" | "saved" | "error";

const SAVE_LABEL: Record<MarkSaveState, string> = {
  idle: "",
  saving: "Salvando…",
  saved: "Salvo",
  error: "Não salvo",
};

interface AnaliseLabMarkCompactEditorProps {
  mark: AnaliseLabMark;
  allPagesSpec: string;
  busy?: boolean;
  saveState?: MarkSaveState;
  onSave: (payload: UpdateAnaliseLabMarkPayload) => void;
  onDelete: () => void;
}

function canEspelharTipo(tipo: string): boolean {
  return (
    tipo === "offset_corte" ||
    tipo === "faixa" ||
    tipo === "sangria" ||
    tipo === "retangulo" ||
    tipo === "seta" ||
    tipo === "circulo" ||
    tipo === "texto"
  );
}

function buildPayload(args: {
  mark: AnaliseLabMark;
  allPages: boolean;
  allPagesSpec: string;
  pageSpec: string;
  cor: AnaliseLabMarkCor;
  rotulo: string;
  espelhar: boolean;
  geom: Record<string, number | string | number[][]>;
}): UpdateAnaliseLabMarkPayload | null {
  const {
    mark,
    allPages,
    allPagesSpec,
    pageSpec,
    cor,
    rotulo,
    espelhar,
    geom,
  } = args;

  let paginas: string;
  let pagina: number;
  if (allPages) {
    if (mark.pagina === 0 && !mark.paginas) {
      return {
        pagina: 0,
        paginas: null,
        geometria: geom,
        rotulo: rotulo || null,
        cor,
        espelhar: canEspelharTipo(mark.tipo) && espelhar,
      };
    }
    if (!allPagesSpec.trim()) return null;
    try {
      parsePageSpec(allPagesSpec);
    } catch {
      return null;
    }
    paginas = allPagesSpec;
    pagina = 1;
  } else {
    if (validatePageSpec(pageSpec)) return null;
    const pages = parsePageSpec(pageSpec);
    pagina = pages[0] ?? mark.paginaOrigem ?? 1;
    paginas = pageSpec;
  }

  let multi = false;
  try {
    multi = parsePageSpec(paginas).length > 1;
  } catch {
    multi = false;
  }

  return {
    pagina,
    paginas,
    geometria: geom,
    rotulo: rotulo || null,
    cor,
    espelhar: canEspelharTipo(mark.tipo) && espelhar && multi,
  };
}

export function AnaliseLabMarkCompactEditor({
  mark,
  allPagesSpec,
  busy = false,
  saveState = "idle",
  onSave,
  onDelete,
}: AnaliseLabMarkCompactEditorProps) {
  const initialSpec =
    mark.paginas?.trim() ||
    (mark.pagina > 0 ? String(mark.pagina) : String(mark.paginaOrigem || 1));
  const [allPages, setAllPages] = useState(
    Boolean(
      (mark.pagina === 0 && !mark.paginas) ||
        (allPagesSpec && mark.paginas?.trim() === allPagesSpec.trim()),
    ),
  );
  const [pageSpec, setPageSpec] = useState(initialSpec);
  const [savedSpec, setSavedSpec] = useState(initialSpec);
  const [cor, setCor] = useState(mark.cor as AnaliseLabMarkCor);
  const [rotulo, setRotulo] = useState(mark.rotulo || "");
  const [espelhar, setEspelhar] = useState(Boolean(mark.espelhar));
  const [geom, setGeom] = useState<Record<string, number | string | number[][]>>({
    ...mark.geometria,
  });
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const flushRef = useRef<(() => void) | null>(null);
  const skipFirst = useRef(true);
  const userChanged = useRef(false);

  const lastMarkIdRef = useRef(mark.id);

  useEffect(() => {
    // Resposta de um salvamento chegando enquanto há edição pendente da mesma marca:
    // não sobrescreve o que a pessoa continua digitando.
    if (timerRef.current && lastMarkIdRef.current === mark.id) return;
    lastMarkIdRef.current = mark.id;
    const spec =
      mark.paginas?.trim() ||
      (mark.pagina > 0 ? String(mark.pagina) : String(mark.paginaOrigem || 1));
    setPageSpec(spec);
    setSavedSpec(spec);
    setAllPages(
      Boolean(
        (mark.pagina === 0 && !mark.paginas) ||
          (allPagesSpec && mark.paginas?.trim() === allPagesSpec.trim()),
      ),
    );
    setCor(mark.cor as AnaliseLabMarkCor);
    setRotulo(mark.rotulo || "");
    setEspelhar(Boolean(mark.espelhar));
    setGeom({ ...mark.geometria });
    skipFirst.current = true;
    userChanged.current = false;
  }, [mark, allPagesSpec]);

  const pageSpecError = useMemo(() => {
    if (allPages) return null;
    return validatePageSpec(pageSpec);
  }, [allPages, pageSpec]);

  const showMirror = useMemo(() => {
    if (!canEspelharTipo(mark.tipo)) return false;
    if (allPages) return Boolean(allPagesSpec);
    if (pageSpecError) return false;
    try {
      return parsePageSpec(pageSpec).length > 1;
    } catch {
      return false;
    }
  }, [allPages, allPagesSpec, mark.tipo, pageSpec, pageSpecError]);

  const scheduleSave = (
    next: Partial<{
      allPages: boolean;
      pageSpec: string;
      cor: AnaliseLabMarkCor;
      rotulo: string;
      espelhar: boolean;
      geom: Record<string, number | string | number[][]>;
    }> = {},
  ) => {
    const payload = buildPayload({
      mark,
      allPages: next.allPages ?? allPages,
      allPagesSpec,
      pageSpec: next.pageSpec ?? pageSpec,
      cor: next.cor ?? cor,
      rotulo: next.rotulo ?? rotulo,
      espelhar: next.espelhar ?? espelhar,
      geom: next.geom ?? geom,
    });
    if (!payload) return;
    if (timerRef.current) clearTimeout(timerRef.current);
    flushRef.current = () => onSave(payload);
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      flushRef.current?.();
    }, 300);
  };

  useEffect(() => {
    if (skipFirst.current) {
      skipFirst.current = false;
      return;
    }
    if (userChanged.current) scheduleSave();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- debounce on field deps
  }, [allPages, pageSpec, cor, rotulo, espelhar, geom]);

  useEffect(
    () => () => {
      // Fechou o editor (Esc, outra marca, outro problema): grava a edição pendente.
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        flushRef.current?.();
      }
    },
    [],
  );

  const setNum = (key: string, value: number) => {
    setGeom((g) => ({ ...g, [key]: value }));
  };

  const showStroke =
    mark.tipo === "seta" || mark.tipo === "circulo" || mark.tipo === "livre";

  return (
    <div onChangeCapture={() => { userChanged.current = true; }} className="space-y-1.5 rounded border border-primary-green/30 bg-white p-1.5">
      <div className="flex items-center justify-between gap-1">
        <span className="text-xs font-semibold text-neutral-700">
          Editar · {labelTipo(mark.tipo)}
        </span>
        <span
          role="status"
          className={`ml-auto text-[11px] ${saveState === "error" ? "text-sagra-danger" : "text-neutral-500"}`}
        >
          {SAVE_LABEL[saveState]}
        </span>
        <button
          type="button"
          disabled={busy}
          title="Excluir marca (Delete)"
          aria-label="Excluir marca"
          className="inline-flex size-7 items-center justify-center rounded text-sagra-danger hover:bg-red-50 disabled:opacity-50"
          onClick={onDelete}
        >
          <Trash2 className="size-3.5" aria-hidden />
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {(mark.tipo === "offset_corte" || mark.tipo === "faixa") && (
          <>
            <label className="flex items-center gap-1 text-xs text-neutral-600">
              Borda
              <select
                value={String(geom["edge"] || "top")}
                disabled={busy}
                onChange={(e) =>
                  setGeom((g) => ({
                    ...g,
                    edge: e.target.value as AnaliseLabEdge,
                  }))
                }
                className={inputClass}
              >
                {EDGE_OPTIONS.map((e) => (
                  <option key={e} value={e}>
                    {labelEdge(e)}
                  </option>
                ))}
              </select>
            </label>
            {mark.tipo === "offset_corte" ? (
              <label className="flex items-center gap-1 text-xs text-neutral-600">
                Offset
                <input
                  type="number"
                  min={0}
                  step={0.5}
                  disabled={busy}
                  value={Number(geom["offsetMm"]) || 0}
                  onChange={(e) =>
                    setNum("offsetMm", Number(e.target.value) || 0)
                  }
                  className={`${inputClass} w-14`}
                />
              </label>
            ) : (
              <>
                <label className="flex items-center gap-1 text-xs text-neutral-600">
                  De
                  <input
                    type="number"
                    min={0}
                    step={0.5}
                    disabled={busy}
                    value={Number(geom["fromMm"]) || 0}
                    onChange={(e) =>
                      setNum("fromMm", Number(e.target.value) || 0)
                    }
                    className={`${inputClass} w-14`}
                  />
                </label>
                <label className="flex items-center gap-1 text-xs text-neutral-600">
                  Até
                  <input
                    type="number"
                    min={0}
                    step={0.5}
                    disabled={busy}
                    value={Number(geom["toMm"]) || 0}
                    onChange={(e) =>
                      setNum("toMm", Number(e.target.value) || 0)
                    }
                    className={`${inputClass} w-14`}
                  />
                </label>
              </>
            )}
          </>
        )}

        {mark.tipo === "sangria" && (
          <>
            <label className="flex items-center gap-1 text-xs text-neutral-600">
              Borda
              <select
                value={String(geom["edge"] || "left")}
                disabled={busy}
                onChange={(e) =>
                  setGeom((g) => ({
                    ...g,
                    edge: e.target.value as AnaliseLabEdge,
                  }))
                }
                className={inputClass}
              >
                {EDGE_OPTIONS_SANGRIA.map((e) => (
                  <option key={e} value={e}>
                    {labelEdge(e)}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-1 text-xs text-neutral-600">
              Prof.
              <input
                type="number"
                min={0.5}
                max={50}
                step={0.5}
                disabled={busy}
                value={Math.abs(Number(geom["fromMm"]) || 0)}
                onChange={(e) => {
                  const depth = Math.max(0.5, Number(e.target.value) || 5);
                  setGeom((g) => ({ ...g, fromMm: -depth, toMm: 0 }));
                }}
                className={`${inputClass} w-14`}
              />
            </label>
          </>
        )}

        {showStroke ? (
          <label className="flex items-center gap-1 text-xs text-neutral-600">
            Espessura
            <select
              value={Number(geom["espessura"]) || 2}
              disabled={busy}
              onChange={(e) =>
                setNum("espessura", Number(e.target.value) || 2)
              }
              className={inputClass}
            >
              <option value={1}>Fina</option>
              <option value={2}>Média</option>
              <option value={3}>Grossa</option>
            </select>
          </label>
        ) : null}

        {mark.tipo === "texto" ? (
          <>
            <label className="flex items-center gap-1 text-xs text-neutral-600">
              Texto
              <input
                value={String(geom["texto"] || "")}
                disabled={busy}
                maxLength={200}
                onChange={(e) =>
                  setGeom((g) => ({ ...g, texto: e.target.value }))
                }
                className={`${inputClass} w-28`}
              />
            </label>
            <label className="flex items-center gap-1 text-xs text-neutral-600">
              pt
              <input
                type="number"
                min={6}
                max={72}
                disabled={busy}
                value={Number(geom["tamanhoPt"]) || 12}
                onChange={(e) =>
                  setNum("tamanhoPt", Number(e.target.value) || 12)
                }
                className={`${inputClass} w-12`}
              />
            </label>
          </>
        ) : null}

        {mark.tipo === "grade" ? (
          <label className="flex items-center gap-1 text-xs text-neutral-600">
            Passo
            <input
              type="number"
              min={1}
              max={50}
              disabled={busy}
              value={Number(geom["stepMm"]) || 10}
              onChange={(e) => setNum("stepMm", Number(e.target.value) || 10)}
              className={`${inputClass} w-12`}
            />
          </label>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <label className="flex items-center gap-1 text-xs text-neutral-700">
          <input
            type="checkbox"
            checked={allPages}
            disabled={busy || !allPagesSpec}
            onChange={(e) => {
              const next = e.target.checked;
              if (next) {
                setSavedSpec(pageSpec);
                setPageSpec(allPagesSpec);
              } else {
                setPageSpec(
                  savedSpec ||
                    String(mark.paginaOrigem || mark.pagina || 1),
                );
              }
              setAllPages(next);
            }}
          />
          Todas as páginas
        </label>

        {!allPages ? (
          <label className="flex items-center gap-1 text-xs text-neutral-600">
            Páginas da marca
            <input
              value={pageSpec}
              disabled={busy}
              onChange={(e) => setPageSpec(e.target.value)}
              placeholder="1-15,20"
              className={`${inputClass} w-24 ${pageSpecError ? "border-sagra-danger" : ""}`}
              title={pageSpecError ?? undefined}
            />
          </label>
        ) : null}

        <AnaliseLabColorSwatches value={cor} onChange={setCor} disabled={busy} />

        <label className="flex items-center gap-1 text-xs text-neutral-600">
          Rótulo
          <input
            value={rotulo}
            disabled={busy}
            maxLength={120}
            onChange={(e) => setRotulo(e.target.value)}
            placeholder="Opcional"
            className={`${inputClass} w-24`}
          />
        </label>

        {showMirror ? (
          <label className="flex items-center gap-1 text-xs text-neutral-700">
            <input
              type="checkbox"
              checked={espelhar}
              disabled={busy}
              onChange={(e) => setEspelhar(e.target.checked)}
            />
            Espelhar
          </label>
        ) : null}
      </div>
    </div>
  );
}
