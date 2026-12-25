import { PageHeader, QueueLink } from "~/components/page";

export default function Missing() {
  return (
    <>
      <PageHeader title="Halaman tidak ditemukan">
        Periksa lagi alamatnya, atau mulai dari antrean.
      </PageHeader>
      <QueueLink />
    </>
  );
}
