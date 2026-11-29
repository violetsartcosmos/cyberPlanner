import { RouterProvider } from "react-router";
import { router } from "./routes/router";
import { NotificationProvider } from "./components/notifications";
import { MedicationMonitor } from "./features/medications/components/medication-monitor";

export default function App() {
  return <NotificationProvider>
    <MedicationMonitor />
    <RouterProvider router={router} />
  </NotificationProvider>;
}
