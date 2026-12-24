import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import MemoryProfileDrawer from "./components/MemoryProfileDrawer";
import AmadeusCallOverlay from "./components/AmadeusCallOverlay";
import WorkspaceAgentDrawer from "./components/WorkspaceAgentDrawer";
import ScreenCaptureButton from "./components/ScreenCaptureButton";
import VoiceInputButton from "./components/VoiceInputButton";
import SidebarToggle from "./components/SidebarToggle";
import "./styles.css";
import "./picker/font/noto-emoji.css";
import "./picker/picker.css";
import "./amadeus-theme.css";
import { applyEmojiStyle } from "./picker/preferences";
import { initLanguage } from "./i18n";
// The page in the user's language (backend/language.txt); English until loaded.
void initLanguage();
applyEmojiStyle();
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
    <div className="am-lab-dock" role="toolbar" aria-label="Amadeus 实验室工具栏">
      <div className="am-lab-dock-inner">
        <SidebarToggle />
        <MemoryProfileDrawer />
        <WorkspaceAgentDrawer />
        <ScreenCaptureButton />
        <VoiceInputButton />
      </div>
    </div>
    <AmadeusCallOverlay />
  </React.StrictMode>
);
