import { Modal } from "./Modal";

export function ShortcutsModal({ onClose }: { onClose: () => void }) {
  return (
    <Modal title="Atalhos de teclado" onClose={onClose}>
      <table className="table">
        <tbody>
          <tr>
            <td>
              <kbd>1</kbd> – <kbd>5</kbd>
            </td>
            <td>Alterna entre Visão geral, Fila, Aprovações, Agenda e Envio</td>
          </tr>
          <tr>
            <td>
              <kbd>J</kbd> / <kbd>K</kbd> ou <kbd>↓</kbd> / <kbd>↑</kbd>
            </td>
            <td>Próxima / anterior exceção na fila</td>
          </tr>
          <tr>
            <td>
              <kbd>/</kbd>
            </td>
            <td>Foca a busca da tela atual</td>
          </tr>
          <tr>
            <td>
              <kbd>Ctrl</kbd> + <kbd>Enter</kbd>
            </td>
            <td>Salva/confirma a correção do documento aberto</td>
          </tr>
          <tr>
            <td>
              <kbd>R</kbd>
            </td>
            <td>Abre o modal de rejeição na fila</td>
          </tr>
          <tr>
            <td>
              <kbd>T</kbd>
            </td>
            <td>Alterna tema escuro / claro</td>
          </tr>
          <tr>
            <td>
              <kbd>?</kbd>
            </td>
            <td>Abre ou fecha este guia</td>
          </tr>
          <tr>
            <td>
              <kbd>Esc</kbd>
            </td>
            <td>Fecha janelas abertas</td>
          </tr>
        </tbody>
      </table>
    </Modal>
  );
}
