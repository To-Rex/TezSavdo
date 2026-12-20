from typing import Optional
from pydantic import BaseModel, Field


class CpuInfo(BaseModel):
    """GET /api/v1/system-monitor/cpu — protsessor holati (psutil)."""

    physical_cores: int = Field(description="Fizik yadrolar soni.", examples=[8])
    total_cores: int = Field(description="Mantiqiy yadrolar soni.", examples=[16])
    percent_usage: float = Field(description="Umumiy yuklanish, foiz (0.5 s o'lchov).", examples=[23.5])
    per_core_percent: list[float] = Field(description="Har yadro yuklanishi, foiz.", examples=[[12.0, 35.5, 8.0, 40.1]])
    frequency_current: Optional[float] = Field(description="Joriy chastota, MHz; aniqlanmasa bo'sh.", examples=[2400.0])
    frequency_min: Optional[float] = Field(description="Minimal chastota, MHz.", examples=[800.0])
    frequency_max: Optional[float] = Field(description="Maksimal chastota, MHz.", examples=[3600.0])


class MemoryInfo(BaseModel):
    """GET /api/v1/system-monitor/memory — operativ xotira (bayt)."""

    total: int = Field(description="Jami RAM, bayt.", examples=[17179869184])
    available: int = Field(description="Bo'sh (ishlatish mumkin) RAM, bayt.", examples=[9663676416])
    used: int = Field(description="Band RAM, bayt.", examples=[7516192768])
    percent: float = Field(description="RAM bandligi, foiz.", examples=[43.8])
    swap_total: int = Field(description="Jami swap, bayt.", examples=[4294967296])
    swap_used: int = Field(description="Band swap, bayt.", examples=[536870912])
    swap_free: int = Field(description="Bo'sh swap, bayt.", examples=[3758096384])
    swap_percent: float = Field(description="Swap bandligi, foiz.", examples=[12.5])


class DiskInfo(BaseModel):
    """Disk bo'limi hajmi (bayt); GET /api/v1/system-monitor/disk."""

    total: int = Field(description="Jami hajm, bayt.", examples=[512110190592])
    used: int = Field(description="Band hajm, bayt.", examples=[210453397504])
    free: int = Field(description="Bo'sh hajm, bayt.", examples=[301656793088])
    percent: float = Field(description="Bandlik, foiz.", examples=[41.1])


class DiskPartition(BaseModel):
    """Ulangan disk bo'limi."""

    device: str = Field(description="Qurilma.", examples=["/dev/sda1"])
    mountpoint: str = Field(description="Ulanish nuqtasi.", examples=["/"])
    fstype: Optional[str] = Field(description="Fayl tizimi turi.", examples=["ext4"])
    opts: str = Field(description="Ulanish parametrlari.", examples=["rw,relatime"])


class NetworkInterface(BaseModel):
    """Tarmoq interfeysi hisoblagichlari (yuklangandan beri); GET /api/v1/system-monitor/network."""

    name: str = Field(description="Interfeys nomi.", examples=["eth0"])
    bytes_sent: int = Field(description="Yuborilgan, bayt.", examples=[8589934592])
    bytes_recv: int = Field(description="Qabul qilingan, bayt.", examples=[42949672960])
    packets_sent: int = Field(description="Yuborilgan paketlar soni.", examples=[12345678])
    packets_recv: int = Field(description="Qabul qilingan paketlar soni.", examples=[23456789])


class SystemInfo(BaseModel):
    """Server haqida umumiy ma'lumot."""

    hostname: str = Field(description="Server nomi.", examples=["tezsavdo-prod-1"])
    os_name: str = Field(description="Operatsion tizim.", examples=["Linux"])
    os_version: str = Field(description="OT versiyasi (kernel).", examples=["#1 SMP PREEMPT_DYNAMIC Ubuntu 6.8.0-45-generic"])
    architecture: str = Field(description="Arxitektura.", examples=["x86_64"])
    processor: str = Field(description="Protsessor nomi; aniqlanmasa N/A.", examples=["x86_64"])
    python_version: str = Field(description="Backend ishlayotgan Python versiyasi.", examples=["3.12.3"])
    boot_time: float = Field(description="Server yoqilgan vaqt, Unix timestamp (soniya).", examples=[1757300000.0])
    uptime_seconds: float = Field(description="Yoqilganidan beri o'tgan vaqt, soniya.", examples=[1058400.0])


class ProcessInfo(BaseModel):
    """Jarayon (CPU bo'yicha kamayib tartiblangan); GET /api/v1/system-monitor/processes."""

    pid: int = Field(description="Jarayon id.", examples=[4123])
    name: str = Field(description="Jarayon nomi.", examples=["uvicorn"])
    cpu_percent: float = Field(description="CPU yuklanishi, foiz.", examples=[12.5])
    memory_percent: float = Field(description="RAM ulushi, foiz.", examples=[3.2])
    status: str = Field(description="Holat (running, sleeping, ...).", examples=["running"])


class DbConnection(BaseModel):
    """PostgreSQL ulanishi (pg_stat_activity)."""

    pid: int = Field(description="Backend jarayon id.", examples=[20451])
    username: Optional[str] = Field(description="Baza foydalanuvchisi.", examples=["postgres"])
    application_name: Optional[str] = Field(description="Ilova nomi (client bergan).", examples=["asyncpg"])
    client_address: Optional[str] = Field(description="Mijoz IP manzili; lokal socket bo'lsa bo'sh.", examples=["10.0.0.5"])
    state: Optional[str] = Field(description="Holat: active, idle, idle in transaction, ...", examples=["idle"])
    query: Optional[str] = Field(description="Oxirgi/joriy so'rov matni.", examples=["SELECT 1"])
    connected_seconds: Optional[float] = Field(description="Holat oxirgi o'zgarganidan beri o'tgan vaqt, soniya.", examples=[42.7])


class DbTableInfo(BaseModel):
    """Jadval hajmi (pg_stat_user_tables), hajm bo'yicha kamayib."""

    table_name: str = Field(description="Jadval nomi.", examples=["sales"])
    row_count: Optional[int] = Field(description="Taxminiy qatorlar soni (n_live_tup).", examples=[125430])
    total_size: str = Field(description="Jadval + indekslar hajmi (pg_size_pretty).", examples=["120 MB"])
    table_size: str = Field(description="Faqat jadval hajmi.", examples=["85 MB"])
    index_size: str = Field(description="Indekslar hajmi.", examples=["35 MB"])


class DatabaseInfo(BaseModel):
    """GET /api/v1/system-monitor/database — joriy tenant bazasi statistikasi."""

    database_name: str = Field(description="Baza nomi (joriy tenant, masalan company_17_db).", examples=["company_17_db"])
    database_size: str = Field(description="Baza hajmi (pg_size_pretty).", examples=["512 MB"])
    database_size_bytes: int = Field(description="Baza hajmi, bayt.", examples=[536870912])
    server_version: str = Field(description="PostgreSQL versiyasi.", examples=["16.3"])
    server_uptime: str = Field(description="PostgreSQL ishlayotgan vaqt (Nd Nh Nm).", examples=["12d 4h 33m"])
    server_uptime_seconds: float = Field(description="PostgreSQL ishlayotgan vaqt, soniya.", examples=[1053180.0])
    active_connections: int = Field(description="Faol (state=active) ulanishlar soni.", examples=[3])
    max_connections: int = Field(description="Ruxsat etilgan maksimal ulanishlar (max_connections).", examples=[100])
    current_transactions: int = Field(description="Hozir bajarilayotgan so'rovlar soni (monitoring so'rovidan tashqari).", examples=[2])
    cache_hit_ratio: Optional[float] = Field(description="Kesh samaradorligi, foiz (heap_blks_hit / jami).", examples=[99.12])
    total_tables: int = Field(description="public sxemadagi jadvallar soni.", examples=[48])
    connections: list[DbConnection] = Field(description="Ulanishlar ro'yxati (joriy ulanishdan tashqari).")
    tables: list[DbTableInfo] = Field(description="Jadvallar hajmi bo'yicha ro'yxat.")


class SystemMonitorResponse(BaseModel):
    """GET /api/v1/system-monitor/ — to'liq tizim holati."""

    system: SystemInfo = Field(description="Server: nomi, OS, ishga tushgan vaqti, Python versiyasi.")
    cpu: CpuInfo = Field(description="Protsessor.")
    memory: MemoryInfo = Field(description="Operativ xotira.")
    disks: list[DiskInfo] = Field(description="Disklar hajmi (har qurilma bir marta).")
    partitions: list[DiskPartition] = Field(description="Ulangan bo'limlar.")
    network: list[NetworkInterface] = Field(description="Tarmoq interfeyslari.")
    top_processes: list[ProcessInfo] = Field(description="CPU bo'yicha eng yuqori 20 jarayon.")
