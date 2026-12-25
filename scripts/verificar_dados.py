"""Verificação manual da camada de dados (não chama o modelo).

ATENÇÃO: restaura os dados iniciais (apaga reservas, visitantes e sessões).
Uso: uv run python scripts/verificar_dados.py
"""

from concurrent.futures import ProcessPoolExecutor

from aurora import repositorio as repo
from aurora.restaurar import restaurar


def _reservar(args):
    apartamento, area, data = args
    return repo.criar_reserva(apartamento, area, data)


def checar(condicao: bool, descricao: str) -> None:
    print(("OK   " if condicao else "FALHA") + " " + descricao)
    if not condicao:
        raise SystemExit(1)


def main() -> None:
    restaurar()

    checar(
        repo.listar_reservas("101") == [{"codigo": "RSV-1377", "area": "quadra", "data": "2030-03-09"}],
        "101 começa só com RSV-1377",
    )
    checar(
        repo.listar_visitantes("302") == [{"nome": "Marina Duarte", "data": "2030-03-16"}],
        "302 começa com Marina Duarte",
    )

    # Isolamento: o 101 não cancela a reserva do 302, nem por área+data nem por código.
    r = repo.cancelar_reserva("101", area="salao-de-festas", data="2030-03-16")
    checar(not r["sucesso"] and "RSV-4821" not in str(r), "101 não cancela reserva do 302 por área+data")
    r = repo.cancelar_reserva("101", codigo="RSV-4821")
    checar(not r["sucesso"] and "RSV-4821" not in str(r), "101 não cancela reserva do 302 por código")
    checar(any(x["codigo"] == "RSV-4821" for x in repo.listar_reservas("302")), "302 mantém RSV-4821")

    # Data ocupada: recusa sem revelar código nem apartamento.
    checar(repo.data_livre("salao-de-festas", "2030-03-16") is False, "salão 2030-03-16 aparece ocupado")
    r = repo.criar_reserva("101", "salao-de-festas", "2030-03-16")
    checar(r == {"sucesso": False, "motivo": "data_ocupada"}, "reserva em data ocupada é recusada sem vazar dados")

    # Cancelamento da própria reserva e código nunca repetido.
    r = repo.cancelar_reserva("101", area="quadra", data="2030-03-09")
    checar(r["sucesso"] and r["codigo"] == "RSV-1377", "101 cancela a própria RSV-1377")
    checar(repo.listar_reservas("101") == [], "RSV-1377 sumiu das reservas ativas do 101")
    r = repo.criar_reserva("101", "quadra", "2030-03-09")
    checar(r["sucesso"] and r["codigo"] != "RSV-1377", "nova reserva na mesma área/data recebe código novo")

    # Concorrência real: 8 processos tentam a mesma área/data ao mesmo tempo.
    pedidos = [(ap, "salao-de-festas", "2030-05-11") for ap in ["101", "201"] * 4]
    with ProcessPoolExecutor(max_workers=len(pedidos)) as pool:
        resultados = list(pool.map(_reservar, pedidos))
    vencedores = [x for x in resultados if x["sucesso"]]
    recusados = [x for x in resultados if x == {"sucesso": False, "motivo": "data_ocupada"}]
    checar(len(vencedores) == 1, f"concorrência: exatamente 1 vencedor ({len(vencedores)})")
    checar(len(recusados) == len(pedidos) - 1, "concorrência: demais recusados com resposta normal")
    total = sum(
        1
        for ap in ("101", "201")
        for x in repo.listar_reservas(ap)
        if x["area"] == "salao-de-festas" and x["data"] == "2030-05-11"
    )
    checar(total == 1, "101 + 201 somam exatamente 1 reserva do salão em 2030-05-11")

    # Confirmações: resposta única e restrita à sessão.
    repo.registrar_confirmacao("c1", "s1", "reservar_area", {"area": "salao-de-festas", "data": "2030-04-20"})
    checar(len(repo.listar_confirmacoes_pendentes("s1")) == 1, "confirmação aparece como pendente")
    checar(repo.responder_confirmacao("s2", "c1", True) is False, "outra sessão não responde a confirmação")
    checar(repo.responder_confirmacao("s1", "c1", True) is True, "primeira resposta é aceita")
    checar(repo.responder_confirmacao("s1", "c1", True) is False, "reenvio da mesma resposta é recusado")
    checar(repo.responder_confirmacao("s1", "id-inexistente", True) is False, "id inexistente é recusado")

    restaurar()
    print("\nTudo certo. Dados restaurados ao estado inicial.")


if __name__ == "__main__":
    main()
