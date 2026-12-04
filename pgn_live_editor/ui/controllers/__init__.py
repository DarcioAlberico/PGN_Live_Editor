"""Os controladores da janela principal (R-601).

A `MainWindow` so monta paineis, trabalhos em segundo plano e controladores, e
liga uns aos outros. Cada controlador cuida de uma conversa com a pessoa --
sessao, revisao, livro, PDF e diagramas, edicao, aparencia, motor, relatorios e
exportacao -- e fala com os paineis pela API publica deles. Os menus (menus.py)
so ligam cada acao ao controlador que a atende.
"""
