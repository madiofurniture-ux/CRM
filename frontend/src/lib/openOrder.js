// After a quotation converts, open the new order only when this person can read it. The order belongs to the
// quotation's owner, so a converter whose Role lacks Sales "view", or whose sales scope leaves out that owner,
// would land on an access error. The order page loads /sales/{id}/context, so that is the read we try first.
export async function canOpenOrder(api, canDo, id) {
  if (!id) return false;
  if (canDo && !canDo("sales", "view")) return false;
  try {
    await api.get(`/sales/${id}/context`, { skipCache: true });
    return true;
  } catch {
    return false;
  }
}
