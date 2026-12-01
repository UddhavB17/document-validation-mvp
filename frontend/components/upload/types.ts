import { UploadResponse } from "@/lib/api";

export type UploadTab = "zip" | "mapped";
export type CaseType = "Normal Case" | "BT Case";
export type UploadHandler = (result: UploadResponse) => void;

export interface UploadFormProps {
  onUploaded: UploadHandler;
  onFlowStart?: () => void;
  onBusyChange?: (busy: boolean) => void;
}
