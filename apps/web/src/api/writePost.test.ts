import { beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ apiFetch, apiUrl: (path: string) => path }));

import { updateOsHistory } from "@/api/os";
import { setProdutoMaquinaObrigatoria } from "@/api/adminSystem";
import { updateUserIps, updateUserPermissions, updateUserProfile } from "@/api/adminUsers";
import { adminUpdateClienteNav } from "@/api/cliente-portal";
import { deleteUserFace } from "@/features/dashboard-tablet/api";

describe("escritas da home e de acesso", () => {
  beforeEach(() => { apiFetch.mockReset(); apiFetch.mockResolvedValue({ status: "ok" }); });

  it("envia edição de andamento por POST", async () => {
    const payload = { cod_status: "123", situacao: "Teste" } as Parameters<typeof updateOsHistory>[2];
    await updateOsHistory(2026, 42, payload);
    expect(apiFetch).toHaveBeenCalledWith("/os/2026/42/history/update", expect.objectContaining({ method: "POST", body: JSON.stringify(payload) }));
  });

  it("configura máquina obrigatória por POST com o produto e o checkbox no corpo", async () => {
    await setProdutoMaquinaObrigatoria("Folder", true);
    expect(apiFetch).toHaveBeenCalledWith(
      "/admin/system/catalog/produto/maquina-obrigatoria",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ label: "Folder", maquina_obrigatoria: true }) }),
    );
  });

  it("envia alterações administrativas por POST", async () => {
    await updateUserProfile(42, { nome: "Teste" });
    await updateUserIps(42, ["127.0.0.1"]);
    await updateUserPermissions(42, { auth_ativo: true });
    await adminUpdateClienteNav(7, { nav_credencial_depol: true });
    await deleteUserFace(42);
    for (const path of ["/admin/users/42/update", "/admin/users/42/ips/update", "/admin/users/42/permissions/update", "/admin/clientes/7/nav/update", "/admin/users/42/face/delete"]) {
      expect(apiFetch).toHaveBeenCalledWith(path, expect.objectContaining({ method: "POST" }));
    }
  });
});
