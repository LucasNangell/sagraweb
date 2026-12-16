import { TriangleAlert } from "lucide-react";

export function FileReviewAlert({ fileName }: { fileName?: string }) {
  return (
    <div className="mx-3 my-1.5 flex gap-2 rounded-md border border-amber-500 bg-amber-100 px-2.5 py-2 text-xs leading-relaxed text-amber-950">
      <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0">
        {fileName ? <p className="mb-0.5 break-all font-semibold">{fileName}</p> : null}
        <p>
          <strong>Novo arquivo detectado, requer nova análise.</strong>{" "}
          Caso haja alterações, certifique-se de garantir a utilização do arquivo correto
        </p>
      </div>
    </div>
  );
}
