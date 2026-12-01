import { X } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { toast } from "@/components/ui/toastStore";
import { useAccessControl } from "@/features/auth/useAccessControl";
import { homeTestIds } from "@/lib/testId";
import {
  IMPRESSO_EVENT,
  IMPRESSO_MAX_OS,
  buildImpressoUrl,
  impressoInfo,
  normalizarItens,
  type ImpressoRequest,
} from "../utils/impressoReportUrl";
import { RequisicaoFichaViewer } from "./RequisicaoFichaViewer";

const GUIA_STORAGE_KEY = "sagra:impresso-guia";

interface GuiaCampos {
  encaminhadoPor: string;
  para: string;
}

function lerGuiaSalva(): GuiaCampos {
  try {
    const raw = window.localStorage.getItem(GUIA_STORAGE_KEY);
    if (raw) {
      const v = JSON.parse(raw) as Partial<GuiaCampos>;
      return {
        encaminhadoPor: typeof v.encaminhadoPor === "string" ? v.encaminhadoPor : "",
        para: typeof v.para === "string" ? v.para : "",
      };
    }
  } catch {
    // storage indisponível ou inválido
  }
  return { encaminhadoPor: "", para: "" };
}

function salvarGuia(campos: GuiaCampos): void {
  try {
    window.localStorage.setItem(GUIA_STORAGE_KEY, JSON.stringify(campos));
  } catch {
    // ignora
  }
}

type Estado =
  | { etapa: "fechado" }
  | { etapa: "guia"; pedido: ImpressoRequest }
  | { etapa: "visualizar"; pedido: ImpressoRequest; src: string };

/**
 * Host global dos impressos do Access (Checklist, Guia SECOG/SEDIR, Bonecas).
 * Escuta `sagra:os-impresso` (ver `abrirImpresso`), confere a permissão do tipo,
 * pede "Encaminhado por"/"Local destino" para a Guia (parâmetros da consulta no
 * Access) e mostra o relatório no visualizador de impressão.
 */
export function OsImpressosHost() {
  const { can } = useAccessControl();
  const [estado, setEstado] = useState<Estado>({ etapa: "fechado" });
  const [guia, setGuia] = useState<GuiaCampos>(() => lerGuiaSalva());

  useEffect(() => {
    const onPedido = (event: Event) => {
      const detail = (event as CustomEvent<ImpressoRequest>).detail;
      if (!detail) return;
      let info;
      try {
        info = impressoInfo(detail.tipo);
      } catch {
        return;
      }
      if (!can(info.permission)) {
        toast.warning("Você não tem permissão para esta ação.");
        return;
      }
      const itens = normalizarItens(detail.itens ?? []);
      if (itens.length === 0) {
        toast.warning("Selecione ao menos uma OS.");
        return;
      }
      if (itens.length > IMPRESSO_MAX_OS) {
        toast.warning(`Selecione no máximo ${IMPRESSO_MAX_OS} OS por impressão.`);
        return;
      }
      const pedido: ImpressoRequest = { tipo: detail.tipo, itens };
      if (pedido.tipo === "guia") {
        setGuia(lerGuiaSalva());
        setEstado({ etapa: "guia", pedido });
        return;
      }
      setEstado({ etapa: "visualizar", pedido, src: buildImpressoUrl(pedido) });
    };
    window.addEventListener(IMPRESSO_EVENT, onPedido);
    return () => window.removeEventListener(IMPRESSO_EVENT, onPedido);
  }, [can]);

  const fechar = useCallback(() => setEstado({ etapa: "fechado" }), []);

  const confirmarGuia = useCallback(
    (e: FormEvent) => {
      e.preventDefault();
      if (estado.etapa !== "guia") return;
      const campos = {
        encaminhadoPor: guia.encaminhadoPor.trim(),
        para: guia.para.trim(),
      };
      salvarGuia(campos);
      setEstado({
        etapa: "visualizar",
        pedido: estado.pedido,
        src: buildImpressoUrl({ ...estado.pedido, ...campos }),
      });
    },
    [estado, guia],
  );

  if (estado.etapa === "fechado") return null;

  if (estado.etapa === "guia") {
    const qtd = estado.pedido.itens.length;
    return (
      <div
        className="fixed inset-0 z-[10004] flex items-center justify-center bg-black/60 p-4"
        role="dialog"
        aria-modal="true"
        aria-label="Guia SECOG/SEDIR"
        data-testid={homeTestIds.osImpressoGuiaForm}
      >
        <form
          onSubmit={confirmarGuia}
          className="relative w-full max-w-md rounded-lg border-t-4 border-[#24344D] bg-white p-6 shadow-xl"
        >
          <button
            type="button"
            onClick={fechar}
            aria-label="Fechar"
            className="absolute right-3 top-3 text-neutral-500 hover:text-neutral-800"
          >
            <X className="size-5" />
          </button>
          <h3 className="text-lg font-semibold text-primary-green">
            Guia SECOG/SEDIR
          </h3>
          <p className="mt-1 text-sm text-neutral-600">
            {qtd === 1 ? "1 OS selecionada." : `${qtd} OS selecionadas.`}
          </p>
          <label className="mt-4 block text-sm font-medium text-neutral-700">
            Encaminhado por
            <input
              autoFocus
              maxLength={120}
              value={guia.encaminhadoPor}
              onChange={(e) =>
                setGuia((g) => ({ ...g, encaminhadoPor: e.target.value }))
              }
              className="mt-1 w-full rounded border border-sagra-border px-3 py-2 text-sm"
              data-testid={homeTestIds.osImpressoGuiaEncaminhado}
            />
          </label>
          <label className="mt-3 block text-sm font-medium text-neutral-700">
            Local destino
            <input
              maxLength={120}
              value={guia.para}
              onChange={(e) => setGuia((g) => ({ ...g, para: e.target.value }))}
              className="mt-1 w-full rounded border border-sagra-border px-3 py-2 text-sm"
              data-testid={homeTestIds.osImpressoGuiaPara}
            />
          </label>
          <div className="mt-5 flex justify-end gap-2">
            <button
              type="button"
              onClick={fechar}
              className="sagra-btn sagra-btn--neutral sagra-btn--md"
            >
              Cancelar
            </button>
            <button
              type="submit"
              className="sagra-btn sagra-btn--secondary sagra-btn--md"
              data-testid={homeTestIds.osImpressoGuiaConfirmar}
            >
              Gerar guia
            </button>
          </div>
        </form>
      </div>
    );
  }

  const info = impressoInfo(estado.pedido.tipo);
  const qtd = estado.pedido.itens.length;
  const unica = estado.pedido.itens[0];
  const titulo =
    qtd === 1 && unica
      ? `${info.titulo} — OS ${unica.nro}/${unica.ano}`
      : `${info.titulo} — ${qtd} OS`;
  return (
    <RequisicaoFichaViewer
      key={estado.src}
      src={estado.src}
      title={titulo}
      variant="modal"
      onClose={fechar}
      loadingLabel="Gerando impresso…"
    />
  );
}
