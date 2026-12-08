import { Link } from "@tanstack/react-router";

export function PasswordHelpLinks({ ponto }: { ponto?: string }) {
  const point = ponto || undefined;
  return (
    <div className="mt-2 flex flex-wrap justify-between gap-2 text-xs text-secondary-blue">
      <Link to="/login/forgot" search={{ ponto: point, primeiro: undefined }} className="hover:underline">
        Esqueceu a senha?
      </Link>
      <Link to="/login/forgot" search={{ ponto: point, primeiro: true }} className="hover:underline">
        Primeiro Acesso?
      </Link>
    </div>
  );
}
