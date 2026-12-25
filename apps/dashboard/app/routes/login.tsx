import { Form, redirect, useNavigation } from "react-router";
import { Mark } from "~/components/brand";
import { Button } from "~/components/ui/button";
import { Input } from "~/components/ui/input";
import { Label } from "~/components/ui/label";
import { ApiError, api } from "~/lib/api";
import { returnPath } from "~/lib/route";
import type { Route } from "./+types/login";

export async function clientLoader({ request }: Route.ClientLoaderArgs) {
  try {
    await api.me(request.signal);
  } catch (error) {
    if (error instanceof ApiError) return null;
    throw error;
  }
  throw redirect(returnPath(request.url));
}

export async function clientAction({ request }: Route.ClientActionArgs) {
  const form = await request.formData();
  try {
    await api.login(String(form.get("email")), String(form.get("password")));
  } catch (error) {
    if (error instanceof ApiError) return error.message;
    throw error;
  }
  throw redirect(returnPath(request.url));
}

export default function Login({ actionData }: Route.ComponentProps) {
  const checking = useNavigation().state !== "idle";
  return (
    <main className="grid min-h-dvh grid-rows-[1fr_auto_1fr] bg-night px-5">
      <title>Masuk | Sahut</title>
      <div className="self-end text-center text-white">
        <Mark className="mx-auto w-28 text-sunset" />
      </div>
      <div className="mx-auto my-8 w-full max-w-sm rounded-xl bg-white p-6 sm:p-8">
        <h1 className="text-2xl">Masuk ke Sahut</h1>
        <p className="mt-1 mb-6 text-muted-foreground">
          Untuk admin toko Lemari Senja.
        </p>
        <Form method="post" className="grid gap-4">
          <div className="grid gap-1.5">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              required
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="password">Kata sandi</Label>
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          </div>
          <p role="alert" className="font-medium text-destructive empty:hidden">
            {checking ? "" : actionData}
          </p>
          <Button type="submit" disabled={checking}>
            {checking ? "Memeriksa..." : "Masuk"}
          </Button>
        </Form>
      </div>
    </main>
  );
}
