import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { ArrowUpRight, KeyRound, ChartNoAxesCombined } from "lucide-react";
import { api } from "./api";
import "@fontsource-variable/manrope";
import "@fontsource/ibm-plex-mono/500.css";
import "./style.css";
import { Predict } from "./predict";
function App() {
  const [health, setHealth] = useState<{
    auth: boolean;
    generation: boolean;
  }>();
  const [ask, setAsk] = useState(false);
  const [key, setKey] = useState("");
  useEffect(() => {
    const login = () => setAsk(true);
    addEventListener("need-key", login);
    function check() {
      api<{ auth: boolean; generation: boolean }>("/health")
        .then((h) => {
          setHealth(h);
          if (h.auth && !sessionStorage.getItem("predictops-key")) login();
        })
        .catch(() => setHealth(undefined));
    }
    check();
    const timer = setInterval(check, 15000);
    return () => {
      clearInterval(timer);
      removeEventListener("need-key", login);
    };
  }, []);
  return (
    <>
      <header>
        <div className="bar shell">
          <div className="brand">
            <ChartNoAxesCombined size={25} strokeWidth={2.6} />
            PredictOps
          </div>
          <div className="right">
            <small className={health ? "connected" : "disconnected"}>
              {health ? "API online" : "Connecting"}
            </small>
            {health?.auth && (
              <button
                aria-label="Change access key"
                onClick={() => setAsk(true)}
              >
                <KeyRound size={16} />
              </button>
            )}
          </div>
        </div>
      </header>
      <main className="shell">
        <div className="intro">
          <div>
            <div className="eyebrow">Model operations</div>
            <h1>Delivery risk</h1>
            <p>
              Estimate delays, investigate the contributing factors and manage
              model versions.
            </p>
          </div>
          <a className="docs" href="/docs" target="_blank" rel="noreferrer">
            API docs <ArrowUpRight size={15} />
          </a>
        </div>
        {ask ? (
          <form
            className="panel inline"
            onSubmit={(e) => {
              e.preventDefault();
              sessionStorage.setItem("predictops-key", key);
              setAsk(false);
              setKey("");
              location.reload();
            }}
          >
            <label>
              Demo access key
              <input
                type="password"
                value={key}
                onChange={(e) => setKey(e.target.value)}
                required
              />
            </label>
            <button>Connect</button>
          </form>
        ) : (
          <Predict external={!!health?.generation} />
        )}
        <footer>Synthetic sample · For evaluation only</footer>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
