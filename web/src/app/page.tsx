import Navbar from '@/components/Navbar';
import HeroSection from '@/components/HeroSection';
import CapabilitiesSection from '@/components/CapabilitiesSection';
import ArchitectureSection from '@/components/ArchitectureSection';
import DemoSection from '@/components/DemoSection';
import APISection from '@/components/APISection';
import EngineeringSection from '@/components/EngineeringSection';
import Footer from '@/components/Footer';

export default function HomePage() {
  return (
    <>
      <Navbar />
      <div className="frame">
        <main>
          <HeroSection />
          <CapabilitiesSection />
          <ArchitectureSection />
          <EngineeringSection />
          <DemoSection />
          <APISection />
        </main>
        <Footer />
      </div>
    </>
  );
}
