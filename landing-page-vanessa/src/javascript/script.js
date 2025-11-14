document.addEventListener('DOMContentLoaded', () => {
    const formulario = document.getElementById('formularioContato');
    const botaoContato = document.getElementById('botaoContato');
    const botaoFechar = document.getElementById('botaoFecharFormulario');

    if (!formulario || !botaoContato || !botaoFechar) {
        return;
    }

    const abrirFormulario = () => formulario.classList.add('visivel');
    const fecharFormulario = () => formulario.classList.remove('visivel');

    botaoContato.addEventListener('click', (event) => {
        event.preventDefault();
        abrirFormulario();
    });

    botaoFechar.addEventListener('click', fecharFormulario);

    formulario.addEventListener('click', (event) => {
        if (event.target === formulario) {
            fecharFormulario();
        }
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            fecharFormulario();
        }
    });
});
