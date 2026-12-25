import { redirect } from "react-router";
import { ApiError, api } from "~/lib/api";
import { drafts } from "~/lib/drafts";
import { notify } from "~/lib/notice";
import { forget } from "~/lib/route";

export function clientLoader() {
  return redirect("/");
}

export async function clientAction() {
  try {
    await api.logout();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // Sesi yang sudah habis berarti admin memang sudah keluar.
    if (error.status !== 401) {
      notify(`Belum bisa keluar. ${error.message}`);
      return redirect("/");
    }
  }
  drafts.clear();
  forget();
  notify("");
  return redirect("/login");
}
