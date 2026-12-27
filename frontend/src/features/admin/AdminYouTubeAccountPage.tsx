import React, { useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { apiSend, useApiMutation } from "@/hooks/api/useApi";
import {
  YOUTUBE_ACCOUNT_KEY,
  useYouTubeAccount,
  type YouTubeAccountResponse,
  type YouTubeAccountStatus,
} from "./hooks/useAdminQueries";

const STATUS: Record<
  YouTubeAccountStatus,
  {
    label: string;
    badge: React.ComponentProps<typeof Badge>["variant"];
    explain: string;
  }
> = {
  working: {
    label: "Working",
    badge: "default",
    explain: "Age-restricted songs can be downloaded.",
  },
  unchecked: {
    label: "Not checked",
    badge: "outline",
    explain: "YouTube couldn't be asked about this account yet.",
  },
  signed_out: {
    label: "Signed out",
    badge: "destructive",
    explain:
      "YouTube ended this sign-in, so age-restricted songs fail. Export the cookies again and upload the new file.",
  },
  age_unverified: {
    label: "Age not confirmed",
    badge: "destructive",
    explain:
      "YouTube won't show this account age-restricted videos. Play one on YouTube with the account and confirm its age, then check again.",
  },
};

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

/** Link the YouTube account that age-restricted songs are downloaded with. */
const AdminYouTubeAccountPage: React.FC = () => {
  const queryClient = useQueryClient();
  const { data, isLoading, error } = useYouTubeAccount();
  const fileInput = useRef<HTMLInputElement>(null);

  const options = {
    onSuccess: (result: YouTubeAccountResponse) =>
      queryClient.setQueryData(YOUTUBE_ACCOUNT_KEY, result),
    onError: (e: Error) => toast.error(e.message),
  };
  const link = useApiMutation<YouTubeAccountResponse, File>(
    "admin/youtube-account",
    "put",
    {
      ...options,
      mutationFn: async (file) =>
        apiSend("admin/youtube-account", "put", { cookies: await file.text() }),
    },
  );
  const check = useApiMutation<YouTubeAccountResponse, void>(
    "admin/youtube-account/check",
    "post",
    options,
  );
  const unlink = useApiMutation<YouTubeAccountResponse, void>(
    "admin/youtube-account",
    "delete",
    options,
  );

  const account = data?.account;
  const status = account && STATUS[account.status];
  const busy = link.isPending || check.isPending || unlink.isPending;

  const handleFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    // Cleared so picking the same file again still counts as a change.
    e.target.value = "";
    if (file) link.mutate(file);
  };

  return (
    <Card className="max-w-2xl">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          YouTube account
          {status && <Badge variant={status.badge}>{status.label}</Badge>}
        </CardTitle>
        <CardDescription>
          YouTube only lets signed-in adults play age-restricted videos. Link an
          account and those songs download too. It&apos;s used only when YouTube
          asks for an age, never for other songs.
        </CardDescription>
      </CardHeader>

      <CardContent className="space-y-5">
        {error && (
          <p className="text-sm text-destructive-strong">{error.message}</p>
        )}

        {account && status && (
          <div className="space-y-1 text-sm">
            <p>{status.explain}</p>
            <p className="text-muted-foreground">
              Linked {formatWhen(account.linkedAt)}
              {account.checkedAt &&
                ` · Last checked ${formatWhen(account.checkedAt)}`}
            </p>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <input
            ref={fileInput}
            type="file"
            accept=".txt,text/plain"
            className="hidden"
            aria-label="Cookies file"
            onChange={handleFile}
          />
          <Button
            variant={account?.status === "working" ? "outline" : "default"}
            disabled={busy || isLoading}
            onClick={() => fileInput.current?.click()}
          >
            {link.isPending
              ? "Checking with YouTube…"
              : account
                ? "Upload new cookies"
                : "Upload cookies.txt"}
          </Button>
          {account && (
            <>
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => check.mutate()}
              >
                {check.isPending ? "Checking…" : "Check now"}
              </Button>
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button variant="outline" disabled={busy}>
                    Unlink
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Unlink this account?</AlertDialogTitle>
                    <AlertDialogDescription>
                      The saved cookies are deleted, and most age-restricted
                      songs will stop downloading.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>Cancel</AlertDialogCancel>
                    <AlertDialogAction onClick={() => unlink.mutate()}>
                      Unlink
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            </>
          )}
        </div>

        <div className="space-y-2 border-t border-border/40 pt-4 text-sm">
          <h2 className="font-semibold">How to get cookies.txt</h2>
          <ol className="list-decimal space-y-1.5 pl-5 text-muted-foreground">
            <li>
              Use a spare Google account that&apos;s over 18, not your own.
              YouTube can ban accounts used for downloading.
            </li>
            <li>
              Install the{" "}
              <a
                href="https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc"
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-2"
              >
                Get cookies.txt LOCALLY
              </a>{" "}
              extension and allow it in private windows.
            </li>
            <li>Open a private window and sign in to YouTube.</li>
            <li>
              In that same tab, go to{" "}
              <code className="text-foreground">youtube.com/robots.txt</code>{" "}
              and export the cookies with the extension.
            </li>
            <li>
              Close the private window without signing out. If it stays open,
              YouTube replaces the cookies and the file stops working.
            </li>
          </ol>
        </div>
      </CardContent>
    </Card>
  );
};

export default AdminYouTubeAccountPage;
