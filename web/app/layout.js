import { IBM_Plex_Mono, Inter, Newsreader } from "next/font/google";
import Header from "../components/Header";
import "./globals.css";

const serif = Newsreader({ subsets: ["latin"], variable: "--font-serif", axes: ["opsz"] });
const mono = IBM_Plex_Mono({ subsets: ["latin"], variable: "--font-mono", weight: ["400", "500"] });
const sans = Inter({ subsets: ["latin"], variable: "--font-sans" });

export const metadata = { title: "Fourfold: skill, or luck?" };

export default function Layout({ children }) {
  return (
    <html lang="en" className={`${serif.variable} ${mono.variable} ${sans.variable}`} data-scroll-behavior="smooth">
      <body>
        <Header />
        {children}
        <footer><small>fourfold · paper money · not investment advice</small></footer>
      </body>
    </html>
  );
}
