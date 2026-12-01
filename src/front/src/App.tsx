import { RouterProvider } from "react-router-dom";

import { router } from "./AppRoute";
import AuthProvider from "./providers/AuthProvider";
import PreferencesProvider from "./providers/PreferencesProvider";
import ToastProvider from "./providers/ToastProvider";
import TrafficRecorderProvider from "./providers/TrafficRecorderProvider";

export default function App() {
  return (
    <PreferencesProvider>
      <AuthProvider>
        <ToastProvider>
          <TrafficRecorderProvider>
            <RouterProvider router={router} />
          </TrafficRecorderProvider>
        </ToastProvider>
      </AuthProvider>
    </PreferencesProvider>
  );
}
