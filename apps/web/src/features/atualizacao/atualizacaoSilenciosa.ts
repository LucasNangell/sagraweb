import {
  fetchServerBuildId,
  isClientBuildOutdated,
  resolveClientBuildId,
} from "@/components/pwa/pwaUpdateUtils";

import { acompanharUso, podeAtualizarAgora } from "./momentoSeguro";
import { trocarVersao, type AppEmUso, type ResultadoTroca } from "./trocarVersao";

const CONSULTA_MS = 60_000;
const TENTAR_DE_NOVO_MS = 15_000;
const APOS_DESISTIR_MS = 10 * 60_000;
const MAX_FALHAS = 3;
export const RECARGA_STORAGE_KEY = "sagra:recarga-versao";

interface Dependencias {
  buildAtual: string;
  consultar: () => Promise<string | null>;
  podeAgora: () => boolean;
  trocar: (build: string) => Promise<ResultadoTroca>;
  recarregar: () => void;
}

/**
 * Um passo do acompanhamento. Devolve em quantos ms rodar de novo; `null` = trocou.
 * `estado` guarda a versão candidata e as falhas dela entre um passo e outro.
 */
export async function passo(
  estado: { candidata: string | null; falhas: number },
  deps: Dependencias,
): Promise<number | null> {
  const publicada = await deps.consultar();
  if (!publicada || !isClientBuildOutdated(deps.buildAtual, publicada)) {
    estado.candidata = null;
    return CONSULTA_MS;
  }
  if (publicada !== estado.candidata) {
    // Confirma numa segunda leitura (publicação em andamento) e espalha os clientes.
    estado.candidata = publicada;
    estado.falhas = 0;
    return 5_000 + Math.random() * 25_000;
  }
  if (!deps.podeAgora()) return TENTAR_DE_NOVO_MS;

  const resultado = await deps.trocar(publicada);
  if (resultado === "trocada") return null;
  if (resultado === "adiada") return TENTAR_DE_NOVO_MS;
  if (resultado === "indisponivel") return CONSULTA_MS;
  estado.falhas = resultado === "sem-suporte" ? MAX_FALHAS : estado.falhas + 1;
  if (estado.falhas < MAX_FALHAS) return CONSULTA_MS;

  // Último recurso: recarregar, uma vez só por versão.
  estado.falhas = 0;
  if (deps.podeAgora() && sessionStorage.getItem(RECARGA_STORAGE_KEY) !== publicada) {
    sessionStorage.setItem(RECARGA_STORAGE_KEY, publicada);
    deps.recarregar();
  }
  return APOS_DESISTIR_MS;
}

/** Mantém a home e os painéis na versão publicada, sem o usuário perceber. */
export function iniciarAtualizacaoSilenciosa(app: AppEmUso): () => void {
  const pararUso = acompanharUso();
  const estado = { candidata: null, falhas: 0 };
  let timer: ReturnType<typeof setTimeout> | undefined;
  let parado = false;

  const agendar = (ms: number) => {
    timer = setTimeout(() => {
      void passo(estado, {
        buildAtual: resolveClientBuildId(),
        consultar: () => fetchServerBuildId(),
        podeAgora: () => podeAtualizarAgora(app.queryClient.isMutating() > 0),
        trocar: (build) => trocarVersao(build, app),
        recarregar: () => window.location.reload(),
      })
        .catch((motivo) => {
          console.warn("[atualizacao]", motivo);
          return CONSULTA_MS;
        })
        .then((proximo) => {
          if (!parado && proximo !== null) agendar(proximo);
        });
    }, ms);
  };
  agendar(CONSULTA_MS);

  return () => {
    parado = true;
    clearTimeout(timer);
    pararUso();
  };
}
