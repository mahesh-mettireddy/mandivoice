import Icon from "./Icon";
import { useState } from "react";
import { useApp } from "../ctx";
import { ReceiptView } from "../screens/History";

export default function ReceiptLink({ data }: { data: { receipt_id: string; receipt_no: number | string } }) {
  const { t } = useApp();
  const [open, setOpen] = useState(false);
  return open ? <ReceiptView id={data.receipt_id} onClose={() => setOpen(false)} /> : (
    <button data-testid="receipt-link" className="pill-btn" onClick={() => setOpen(true)}><Icon name="receipt" size={16} /> {t("receipt")} #{data.receipt_no}</button>
  );
}