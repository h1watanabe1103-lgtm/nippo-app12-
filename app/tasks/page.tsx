import { getFastApiData } from "@/lib/fastapi-server";
import type { UserOption } from "@/types/daily-report";
import SavedWorkManager from "./saved-work-manager";

export const dynamic = "force-dynamic";

type SearchParams = {
  userId?: string;
};

export default async function SavedWorkPage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const params = await searchParams;
  const userResult = await getFastApiData<{ users: UserOption[] }>("/users");
  const users = userResult.users;

  const requestedUserId = Number(params.userId);
  const initialUserId = users.some((user) => user.id === requestedUserId)
    ? requestedUserId
    : users[0]?.id;

  return <SavedWorkManager users={users} initialUserId={initialUserId} />;
}
