import { apiFetch } from "@/lib/apiFetch";
import { useQuery } from "@tanstack/react-query";
import { getAuthHeaders, handleUnauthorized } from "./useApi";
import type { ArtistListItem, ShowListItem } from "@/types/api.gen";

export type Artist = ArtistListItem & {
  /** A musical/soundtrack show folded into the artist list, not a real artist row. */
  isShow?: boolean;
};

/** Every song an artist row opens onto: their own, then the ones they guest on. */
export const artistSongTotal = (
  artist: Pick<Artist, "ownCount" | "featuredCount">,
): number => artist.ownCount + artist.featuredCount;

type Show = ShowListItem;

interface UseArtistsParams {
  search?: string;
}

interface UseArtistsResult {
  artists: Artist[];
  isLoading: boolean;
  error: unknown;
}

export function useArtists({
  search = "",
}: UseArtistsParams = {}): UseArtistsResult {
  const queryKey = ["artists", { search }];
  const queryFn = async () => {
    const params = new URLSearchParams();
    if (search.trim()) params.set("search", search);

    const [artistsRes, showsRes] = await Promise.all([
      apiFetch(`/api/songs/artists?${params.toString()}`, {
        headers: { ...getAuthHeaders() },
      }),
      apiFetch(`/api/songs/shows?${params.toString()}`, {
        headers: { ...getAuthHeaders() },
      }),
    ]);
    // A rejected sign-in must log out and say so, not read as an empty library.
    handleUnauthorized(artistsRes);
    handleUnauthorized(showsRes);
    if (!artistsRes.ok) throw new Error("Failed to fetch artists");
    if (!showsRes.ok) throw new Error("Failed to fetch shows");

    const artistsData = await artistsRes.json();
    const showsData = await showsRes.json();

    const artists: Artist[] = Array.isArray(artistsData.artists)
      ? artistsData.artists
      : [];
    const shows: Show[] = Array.isArray(showsData.shows) ? showsData.shows : [];

    // Shows aren't real artist rows, so they get a synthetic id — negative,
    // never collides with a real (positive, serial) artist id.
    const showsAsArtists: Artist[] = shows.map((show, i) => ({
      id: -(i + 1),
      name: show.name,
      sortName: show.sortName,
      ownCount: show.songCount,
      featuredCount: 0,
      firstLetter: show.firstLetter,
      youtubeMusicArtistId: null,
      listed: true,
      isShow: true,
    }));

    return [...artists, ...showsAsArtists].sort((a, b) =>
      a.sortName.localeCompare(b.sortName, undefined, { numeric: true }),
    );
  };

  const { data, isLoading, error } = useQuery({
    queryKey,
    queryFn,
    staleTime: 5 * 60 * 1000, // 5 minutes
  });

  return {
    artists: data ?? [],
    isLoading,
    error,
  };
}
