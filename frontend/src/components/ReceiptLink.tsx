import { useState } from "react";
import { useApp } from "../ctx";
import { ReceiptView } from "../screens/History";

export default function ReceiptLink({ data }: { data: { receipt_id: string; receipt_no: number | string } }) {
  const { t } = useApp();
  const [open, setOpen] = useState(false);
  return open ? <ReceiptView id={data.receipt_id} onClose={() => setOpen(false)} /> : (
    <button className="min-h-12 rounded-xl border border-leaf-600 px-3 text-leaf-700" onClick={() => setOpen(true)}>🧾 {t("receipt")} #{data.receipt_no}</button>
  );
}