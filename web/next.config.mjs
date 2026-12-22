export default {
  // Links to the old static pages keep working.
  redirects: async () => [
    { source: "/index.html", destination: "/", permanent: true },
    { source: "/standings.html", destination: "/standings", permanent: true },
  ],
};
