# Ficha de Cenário

**ID do cenário:** CEN-CHK-39
**Domínio:** CHK
**Nome do cenário:** Pagar com carteira digital sem saldo
**Ator:** Cliente autenticado
**Fluxo:** Na etapa de pagamento, escolher a carteira (Wallet) com saldo 0 e tentar avançar.

## Pré-condição (estado inicial)

Cliente autenticado (conta nova, saldo 0); produto no carrinho; método de entrega selecionado.

## Descrição do cenário

Cliente autenticado executa o fluxo 'Na etapa de pagamento, escolher a carteira (Wallet) com saldo 0 e tentar avançar.'. A descrição corresponde ao cenário 'Pagar com carteira digital sem saldo' e deve ser interpretada em conjunto com as evidências registradas nos passos.

## Resultado observado (mudança de estado)

Durante a execução, foram observadas as seguintes mudanças na interface:
1. URL: http://127.0.0.1:3000/#/payment/shop → http://127.0.0.1:3000/#/basket Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! Texto transitório capturado: Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ | Apple Juice (1000ml) 1 1.99¤ | Apple Juice (1000ml) | 1 | 1.99¤ Mensagem transitória: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order! | Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order! | Checkout | You will gain 0 Bonus Points from this order! | Your Basket
2. URL: http://127.0.0.1:3000/#/basket → http://127.0.0.1:3000/#/address/select Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Select an address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil addAdd New Address navigate_nextContinue Texto transitório capturado: Select an address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil addAdd New Address navigate_nextContinue | Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil | Cliente Teste | Rua Teste, 100, Fortaleza, CE, 60000000 | Brazil Mensagem transitória: Checkout | Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! | menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! | menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Select an address addAdd New Address navigate_nextContinue | Select an address addAdd New Address navigate_nextContinue
3. URL: http://127.0.0.1:3000/#/address/select → http://127.0.0.1:3000/#/payment/shop Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN My Payment Options Add new card Add a credit or debit card Pay using wallet Wallet Balance 0.00 Pay 1.99¤ Add a coupon Add a coup

## Mensagens exibidas ao usuário

- menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- Checkout
- You will gain 0 Bonus Points from this order!
- Your Basket
- Your Basket Total Price: 0¤
- Total Price: 0¤
- (cen-cen-chk-39-a555a53007@example.com)
- Your Basket (cen-cen-chk-39-a555a53007@example.com)
- Your Basket (cen-cen-chk-39-a555a53007@example.com) Total Price: 0¤
- Your Basket (cen-cen-chk-39-a555a53007@example.com) Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-39-a555a53007@example.com) Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order!
- menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order!
- Total Price: 1.99¤
- Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤
- Apple Juice (1000ml) 1 1.99¤
- Apple Juice (1000ml)
- 1
- 1.99¤

## Dados manipulados

Dados declarados no cenário: —
Passo 1: /#/basket
Passo 5: /#/payment/shop

## Coerente com loja de sucos?

Sim.

## Justificativa

Não se paga com saldo inexistente.

## Descrição funcional do cenário

Cliente autenticado executa o fluxo 'Na etapa de pagamento, escolher a carteira (Wallet) com saldo 0 e tentar avançar.'. A descrição corresponde ao cenário 'Pagar com carteira digital sem saldo' e deve ser interpretada em conjunto com as evidências registradas nos passos.

## Passos Executados

| # | Ação do usuário | Dados informados | Resposta da interface |
|---|---|---|---|
| 1 | Abrir a rota /#/basket | /#/basket | URL: http://127.0.0.1:3000/#/payment/shop → http://127.0.0.1:3000/#/basket Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! Texto transitório capturado: Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ \| Apple Juice (1000ml) 1 1.99¤ \| Apple Juice (1000ml) \| 1 \| 1.99¤ Mensagem transitória: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order! \| Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order! \| Checkout \| You will gain 0 Bonus Points from this o |
| 2 | Aguardar a atualização da interface |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! |
| 3 | Clicar em "Checkout" |  | URL: http://127.0.0.1:3000/#/basket → http://127.0.0.1:3000/#/address/select Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Select an address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil addAdd New Address navigate_nextContinue Texto transitório capturado: Select an address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil addAdd New Address navigate_nextContinue \| Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil \| Cliente Teste \| Rua Teste, 100, Fortaleza, CE, 60000000 \| Brazil Mensagem transitória: Checkout \| Your Basket (cen-cen-chk-39-a555a53007@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! \| menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN You |
| 4 | Aguardar a atualização da interface |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Select an address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil addAdd New Address navigate_nextContinue |
| 5 | Abrir a rota /#/payment/shop | /#/payment/shop | URL: http://127.0.0.1:3000/#/address/select → http://127.0.0.1:3000/#/payment/shop Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN My Payment Options Add new card Add a credit or debit card Pay using wallet Wallet Balance 0.00 Pay 1.99¤ Add a coupon Add a coupon code to receive discounts Other payment options navigate_before Back You can review this order before it is finalized. \| navigate_next Continue Texto transitório capturado: 0.00 \| Wallet Balance 0.00 \| Pay using wallet Wallet Balance 0.00 Pay 1.99¤ \| menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN My Payment Options Add new card Add a credit or debit card Pay using wallet Wallet Balance 0.00 Pay 1.99¤ Add a coupon Add a coupon code to receive discounts Other payment options navigate_before Back You  |
| 6 | Aguardar a atualização da interface |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN My Payment Options Add new card Add a credit or debit card Pay using wallet Wallet Balance 0.00 Pay 1.99¤ Add a coupon Add a coupon code to receive discounts Other payment options navigate_before Back You can review this order before it is finalized. navigate_next Continue |
| 7 | Conferir que "Wallet Balance 0.00" aparece; "Pay 1.99¤" aparece |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN My Payment Options Add new card Add a credit or debit card Pay using wallet Wallet Balance 0.00 Pay 1.99¤ Add a coupon Add a coupon code to receive discounts Other payment options navigate_before Back You can review this order before it is finalized. navigate_next Continue |
| 8 | ASSERT_DISABLED |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN My Payment Options Add new card Add a credit or debit card Pay using wallet Wallet Balance 0.00 Pay 1.99¤ Add a coupon Add a coupon code to receive discounts Other payment options navigate_before Back You can review this order before it is finalized. navigate_next Continue |
