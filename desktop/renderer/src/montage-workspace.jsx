import React from "react";
import { Clapperboard } from "lucide-react";
import { MontageEditor } from "./montage.jsx";

export function MontageWorkspace({
  draft,
  onDraftChange,
  disabled = false,
  error = ""
}) {
  return (
    <main className="montageWorkspace">
      <header className="montageWorkspaceHeader">
        <div>
          <p className="montageWorkspaceKicker">Montaj çalışma alanı</p>
          <h2>Videolarından tek bir akış oluştur</h2>
          <p>
            Kaynaklarını ekle, istediğin bölümleri kesit olarak seç ve final
            sırasını timeline üzerinde belirle.
          </p>
        </div>
        <Clapperboard aria-hidden="true" size={28} />
      </header>

      <MontageEditor
        draft={draft}
        onChange={onDraftChange}
        disabled={disabled}
        error={error}
      />
    </main>
  );
}
