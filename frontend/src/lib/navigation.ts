import { Bell, BookOpen, CalendarDays, Cpu, FlaskConical, House, Settings, Shield, Sparkles, UsersRound } from "lucide-react"

export const sections = [
  { path: "/", label: "Home", icon: House, description: "Your starting point for AI technology and security intelligence." },
  { path: "/ai-technology", label: "AI Technology", icon: Cpu, description: "Track model releases, research breakthroughs, and developments in AI infrastructure." },
  { path: "/ai-security", label: "AI Security", icon: Shield, description: "Track AI security advisories, safety research, and defensive developments." },
  { path: "/research", label: "Research", icon: FlaskConical, description: "Explore topics and synthesize findings across sources." },
  { path: "/ai-assistant", label: "AI Assistant", icon: Sparkles, description: "Ask questions about developments in AI technology and security." },
  { path: "/library", label: "Library", icon: BookOpen, description: "Find saved articles and research in one place." },
  { path: "/alerts", label: "Alerts", icon: Bell, description: "Follow topics and manage notifications." },
  { path: "/settings", label: "Settings", icon: Settings, description: "Manage your workspace preferences." },
  { path: "/admin", label: "Admin", icon: UsersRound, description: "Monitor providers and manage news collection." },
  { path: "/briefing", label: "Daily briefing", icon: CalendarDays, description: "Read or listen to your personalized daily edition." },
] as const

