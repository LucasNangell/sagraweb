import { useState } from "react";
import type { ProvaWebCapaCrop, ProvaWebPageMeta } from "@/api/provaWeb";
import { defaultCapaCrop } from "../prova-web/ProvaWebCoverWizard";
import { automaticCut, mediaSize, type Format } from "./analiseLabCut";
import { LabCutLines } from "./LabCutLines";

export function LabCoverCut({ page, source, format, current, saving, onConfirm, onCancel }: {
  page: ProvaWebPageMeta;
  source: string;
  format: Format;
  current?: ProvaWebCapaCrop;
  saving: boolean;
  onConfirm: (cover: ProvaWebCapaCrop) => void;
  onCancel: () => void;
}) {
  const [spine, setSpine] = useState(current?.layout === "spread" ? String(current.lombadaMm) : "");
  const [ears, setEars] = useState(Boolean(current?.orelhaEsquerdaMm || current?.orelhaDireitaMm));
  const [ear, setEar] = useState(String(current?.orelhaEsquerdaMm || current?.orelhaDireitaMm || ""));
  const cover = {
    ...(current?.layout === "spread" ? current : defaultCapaCrop("spread")),
    lombadaMm: Number(spine),
    orelhaEsquerdaMm: ears ? Number(ear) : 0,
    orelhaDireitaMm: ears ? Number(ear) : 0,
  };
  const { width, height } = mediaSize(page);
  const crop = automaticCut(page, format, cover);
  const valid = spine !== "" && Number(spine) >= 0 && (!ears || Number(ear) > 0)
    && crop && (width - Number(spine)) / 2 - cover.orelhaEsquerdaMm - Math.max(crop.left, crop.right) >= 5;
  return (
    <form className="flex flex-wrap items-center gap-3 border-b border-sagra-border bg-white p-3 text-sm"
      onSubmit={(event) => {
        event.preventDefault();
        if (valid && !saving) onConfirm({ ...cover, crop: crop! });
      }}>
      <div className="relative">
        <img className="block max-h-28 max-w-52" src={source} alt="Capa aberta" />
        {valid && <LabCutLines width={width} height={height} crop={crop} cover={cover} />}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <strong>Medidas da capa aberta</strong>
        <div className="flex flex-wrap items-center gap-3">
          <label>Lombada (mm)
            <input type="number" required min="0" step="any" value={spine} placeholder="0 se não houver"
              className="ml-2 w-32 rounded border px-2 py-1" onChange={(e) => setSpine(e.target.value)} />
          </label>
          <label><input type="checkbox" checked={ears} onChange={(e) => setEars(e.target.checked)} /> Tem orelhas</label>
          {ears && <label>Cada orelha (mm)
            <input type="number" required min="0" step="any" value={ear}
              className="ml-2 w-20 rounded border px-2 py-1" onChange={(e) => setEar(e.target.value)} />
          </label>}
        </div>
        {!valid && spine && (!ears || ear) && (
          <p role="alert">Confira o formato e as medidas. A capa precisa comportar as duas faces, a lombada e as orelhas.</p>
        )}
        <div className="flex flex-wrap gap-2">
          <button type="submit" className="sagra-btn sagra-btn--primary" disabled={!valid || saving}>Confirmar medidas</button>
          <button type="button" className="sagra-btn sagra-btn--outline" disabled={saving} onClick={onCancel}>
            {current?.layout === "spread" ? "Cancelar" : "Manter páginas separadas"}
          </button>
        </div>
      </div>
    </form>
  );
}
