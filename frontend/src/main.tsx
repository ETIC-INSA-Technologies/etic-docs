import "./valeurAbsente";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createBrowserRouter } from "react-router-dom";
import "./index.css";
import { routes } from "./router";

const router = createBrowserRouter(routes);

const racine = document.getElementById("root");
if (!racine) throw new Error("Élément #root introuvable dans index.html.");

createRoot(racine).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
