# Ficha de Cenário

**ID do cenário:** CEN-CHK-26
**Domínio:** CHK
**Nome do cenário:** Conferir total no resumo
**Ator:** Cliente
**Fluxo:** Comparar o total exibido no carrinho com o total do resumo.

## Pré-condição (estado inicial)

Carrinho e checkout preparados.

## Descrição do cenário

Cliente executa o fluxo 'Comparar o total exibido no carrinho com o total do resumo.'. A descrição corresponde ao cenário 'Conferir total no resumo' e deve ser interpretada em conjunto com as evidências registradas nos passos.

## Resultado observado (mudança de estado)

Durante a execução, foram observadas as seguintes mudanças na interface:
1. URL: http://127.0.0.1:3000/#/order-summary → http://127.0.0.1:3000/#/basket Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! Texto transitório capturado: Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ | Apple Juice (1000ml) 1 1.99¤ | Apple Juice (1000ml) | 1 | 1.99¤ Mensagem transitória: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order! | This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order! | Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order! | Checkout | You will gain 0 Bonus Points from this order!
2. URL: http://127.0.0.1:3000/#/basket → http://127.0.0.1:3000/#/order-summary Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Delivery Address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil Phone Number 8599999999 Payment Method Card ending in 0002 Card Holder" Cliente Teste Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Order Summary Items 1.99¤ Delivery 0.00¤ Promotion 0.00¤ Total Price 1.99¤ monetization_onPlace your order and pay You will gain 0 Bonus Points from this order! Texto transitório capturado: Payment Method | Card ending in | Card ending in 0002 | Card Holder" | Card Holder" Cliente Teste Mensagem transitória: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Order Summary Items 0.00¤ Delivery 0.00¤ Promotion 0.00¤ Total Price 0.00¤ monetization_onPlace your order and pay You will gain 0 Bonus Points from this order! | This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Order Summary Items 0.00¤ Delivery 0.00¤ Promotion 0.00¤ Total Pr

## Mensagens exibidas ao usuário

- menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- Checkout
- You will gain 0 Bonus Points from this order!
- Your Basket
- Your Basket Total Price: 0¤
- Total Price: 0¤
- (cen-cen-chk-26-e294f5e501@example.com)
- Your Basket (cen-cen-chk-26-e294f5e501@example.com)
- Your Basket (cen-cen-chk-26-e294f5e501@example.com) Total Price: 0¤
- Your Basket (cen-cen-chk-26-e294f5e501@example.com) Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-26-e294f5e501@example.com) Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order!
- Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order!
- menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order!
- This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order!
- Total Price: 1.99¤
- Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤
- Apple Juice (1000ml) 1 1.99¤
- Apple Juice (1000ml)

## Dados manipulados

Dados declarados no cenário: Nenhum dado adicional.
Passo 1: /#/basket
Passo 4: /#/order-summary

## Coerente com loja de sucos?

Sim.

## Justificativa

A consistência do valor é essencial para confirmar a compra.

## Descrição funcional do cenário

Cliente executa o fluxo 'Comparar o total exibido no carrinho com o total do resumo.'. A descrição corresponde ao cenário 'Conferir total no resumo' e deve ser interpretada em conjunto com as evidências registradas nos passos.

## Passos Executados

| # | Ação do usuário | Dados informados | Resposta da interface |
|---|---|---|---|
| 1 | Abrir a rota /#/basket | /#/basket | URL: http://127.0.0.1:3000/#/order-summary → http://127.0.0.1:3000/#/basket Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! Texto transitório capturado: Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ \| Apple Juice (1000ml) 1 1.99¤ \| Apple Juice (1000ml) \| 1 \| 1.99¤ Mensagem transitória: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Total Price: 0¤ Checkout You will gain 0 Bonus Points from this order! \| This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search |
| 2 | Aguardar a atualização da interface |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! |
| 3 | Conferir que "Total Price: 1.99¤" aparece |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Total Price: 1.99¤ Checkout You will gain 0 Bonus Points from this order! |
| 4 | Abrir a rota /#/order-summary | /#/order-summary | URL: http://127.0.0.1:3000/#/basket → http://127.0.0.1:3000/#/order-summary Texto visível: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Delivery Address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil Phone Number 8599999999 Payment Method Card ending in 0002 Card Holder" Cliente Teste Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Order Summary Items 1.99¤ Delivery 0.00¤ Promotion 0.00¤ Total Price 1.99¤ monetization_onPlace your order and pay You will gain 0 Bonus Points from this order! Texto transitório capturado: Payment Method \| Card ending in \| Card ending in 0002 \| Card Holder" \| Card Holder" Cliente Teste Mensagem transitória: menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Your Basket Order Summary Items 0.00¤ De |
| 5 | Aguardar a atualização da interface |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Delivery Address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil Phone Number 8599999999 Payment Method Card ending in 0002 Card Holder" Cliente Teste Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Order Summary Items 1.99¤ Delivery 0.00¤ Promotion 0.00¤ Total Price 1.99¤ monetization_onPlace your order and pay You will gain 0 Bonus Points from this order! |
| 6 | Conferir que "Items 1.99¤" aparece |  | Nenhuma mudança visual relevante detectada. Texto observado durante a ação: This website uses fruit cookies to ensure you get the juiciest tracking experience. But me wait! Me want it! menu OWASP Juice Shop search search close account_circle Account shopping_cart Your Basket 1 language EN Delivery Address Cliente Teste Rua Teste, 100, Fortaleza, CE, 60000000 Brazil Phone Number 8599999999 Payment Method Card ending in 0002 Card Holder" Cliente Teste Your Basket (cen-cen-chk-26-e294f5e501@example.com) Apple Juice (1000ml) 1 1.99¤ Order Summary Items 1.99¤ Delivery 0.00¤ Promotion 0.00¤ Total Price 1.99¤ monetization_onPlace your order and pay You will gain 0 Bonus Points from this order! |
