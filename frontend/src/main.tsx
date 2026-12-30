import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ApiError, organizationId } from "./api";
import { App } from "./App";
import "./styles.css";

const onError = (error: unknown) => {
  // The session ended, so go back to the sign-in page.
  if (error instanceof ApiError && error.status === 401) client.setQueryData(["me"], null);
};
const client = new QueryClient({
  queryCache: new QueryCache({ onError }),
  mutationCache: new MutationCache({ onError }),
  defaultOptions: {
    queries: {
      retry: (count, error) =>
        count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter basename={organizationId === null ? "/" : `/o/${organizationId}`}>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
