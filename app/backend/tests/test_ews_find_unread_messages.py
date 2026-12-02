"""Testes — FindItem de não lidos (sem SortOrder no servidor, ordenação local)."""
from __future__ import annotations

from typing import List, Tuple

from lxml import etree

from services.ews_service import EWSService, MailboxFolderTarget

TARGET = MailboxFolderTarget(
    mailbox="caixa@camara.leg.br",
    folder_type="folder_id",
    folder_label="Entrada de Provas",
    folder_id="AAMkFolder",
)


def _message(item_id: str, date: str, *, is_read: bool = False) -> str:
    return f"""
            <t:Message>
              <t:ItemId Id="{item_id}" ChangeKey="CK-{item_id}"/>
              <t:Subject>Assunto {item_id}</t:Subject>
              <t:DateTimeReceived>{date}</t:DateTimeReceived>
              <t:HasAttachments>false</t:HasAttachments>
              <t:IsRead>{'true' if is_read else 'false'}</t:IsRead>
              <t:From><t:Mailbox><t:Name>Remetente</t:Name>
                <t:EmailAddress>rem@camara.leg.br</t:EmailAddress></t:Mailbox></t:From>
            </t:Message>"""


def _find_response(messages: List[str], *, includes_last: bool = True) -> etree._Element:
    xml = f"""
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"
               xmlns:m="http://schemas.microsoft.com/exchange/services/2006/messages"
               xmlns:t="http://schemas.microsoft.com/exchange/services/2006/types">
  <soap:Body>
    <m:FindItemResponse>
      <m:ResponseMessages>
        <m:FindItemResponseMessage ResponseClass="Success">
          <m:ResponseCode>NoError</m:ResponseCode>
          <m:RootFolder TotalItemsInView="{len(messages)}"
                        IncludesLastItemInRange="{'true' if includes_last else 'false'}">
            <t:Items>{''.join(messages)}</t:Items>
          </m:RootFolder>
        </m:FindItemResponseMessage>
      </m:ResponseMessages>
    </m:FindItemResponse>
  </soap:Body>
</soap:Envelope>"""
    return etree.fromstring(xml.encode("utf-8"))


def _service(responses: List[etree._Element]) -> Tuple[EWSService, List[str]]:
    svc = EWSService(ews_url="https://ews.invalid/EWS/Exchange.asmx", username="u", password="p")
    sent: List[str] = []
    queue = list(responses)

    def fake_post(soap_xml: str):
        sent.append(soap_xml)
        return queue.pop(0)

    svc._post = fake_post  # type: ignore[method-assign]
    return svc, sent


def test_consulta_restringe_nao_lidos_sem_sortorder():
    svc, sent = _service([_find_response([_message("A", "2026-12-02T10:00:00Z")])])

    items = svc.find_unread_messages(TARGET, max_items=20)

    assert [it["item_id"] for it in items] == ["A"]
    assert len(sent) == 1
    assert 'FieldURI="message:IsRead"' in sent[0]
    assert '<t:Constant Value="false"/>' in sent[0]
    # A visão "restrição + ordenação" ficava desatualizada no Exchange (0 itens).
    assert "SortOrder" not in sent[0]


def test_ordena_por_data_desc_e_limita_max_items():
    svc, _ = _service(
        [
            _find_response(
                [
                    _message("antigo", "2026-11-01T08:00:00Z"),
                    _message("novo", "2026-12-02T09:00:00Z"),
                    _message("meio", "2026-11-20T12:00:00Z"),
                ]
            )
        ]
    )

    items = svc.find_unread_messages(TARGET, max_items=2)

    assert [it["item_id"] for it in items] == ["novo", "meio"]
    assert items[0]["sender_email"] == "rem@camara.leg.br"
    assert items[0]["change_key"] == "CK-novo"


def test_pagina_ate_ultimo_item_e_ignora_lidos_e_duplicados():
    svc, sent = _service(
        [
            _find_response(
                [_message("p1", "2026-11-10T00:00:00Z"), _message("lido", "2026-12-01T00:00:00Z", is_read=True)],
                includes_last=False,
            ),
            _find_response(
                [_message("p1", "2026-11-10T00:00:00Z"), _message("p2", "2026-12-01T00:00:00Z")],
                includes_last=True,
            ),
        ]
    )

    items = svc.find_unread_messages(TARGET, max_items=20)

    assert [it["item_id"] for it in items] == ["p2", "p1"]
    assert len(sent) == 2
    assert 'Offset="0"' in sent[0]
    assert f'Offset="{EWSService.UNREAD_PAGE_SIZE}"' in sent[1]


def test_respeita_teto_de_varredura():
    pages = [
        _find_response([_message(f"m{i}", f"2026-11-{(i % 28) + 1:02d}T00:00:00Z")], includes_last=False)
        for i in range(20)
    ]
    svc, sent = _service(pages)

    svc.find_unread_messages(TARGET, max_items=20)

    expected_calls = -(-EWSService.UNREAD_SCAN_CAP // EWSService.UNREAD_PAGE_SIZE)
    assert len(sent) == expected_calls
