#!/usr/bin/env python3
"""
Database setup script for Traffic Monitoring System.

This script:
1. Creates the database
2. Creates a dedicated user with appropriate permissions
3. Executes the schema.sql file
4. Inserts initial site configuration
"""

import getpass
import secrets
import string
import sys
from pathlib import Path

import mysql.connector
from mysql.connector import Error as MySQLError


def generate_password(length=20):
    """Generate a secure random password."""
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    password = ''.join(secrets.choice(alphabet) for _ in range(length))
    return password


def get_root_credentials():
    """Get MySQL root credentials from user."""
    print("=" * 80)
    print("Traffic Monitor Database Setup")
    print("=" * 80)
    print()
    print("This script will create the database and user for the Traffic Monitor.")
    print("You need MySQL root credentials to proceed.")
    print()

    host = input("MySQL host [localhost]: ").strip() or "localhost"
    port = input("MySQL port [3306]: ").strip() or "3306"
    root_user = input("MySQL root user [root]: ").strip() or "root"
    root_password = getpass.getpass("MySQL root password: ")

    return {
        'host': host,
        'port': int(port),
        'user': root_user,
        'password': root_password
    }


def connect_to_mysql(credentials):
    """Connect to MySQL server."""
    try:
        connection = mysql.connector.connect(
            host=credentials['host'],
            port=credentials['port'],
            user=credentials['user'],
            password=credentials['password']
        )
        return connection
    except MySQLError as e:
        print(f"Error connecting to MySQL: {e}")
        sys.exit(1)


def create_database(connection, db_name):
    """Create the database."""
    cursor = connection.cursor()

    try:
        # Drop database if exists (ask for confirmation)
        cursor.execute(f"SHOW DATABASES LIKE '{db_name}'")
        if cursor.fetchone():
            confirm = input(f"\nDatabase '{db_name}' already exists. Drop and recreate? (yes/no): ")
            if confirm.lower() == 'yes':
                cursor.execute(f"DROP DATABASE {db_name}")
                print(f"Dropped existing database: {db_name}")
            else:
                print("Using existing database")
                return

        cursor.execute(f"CREATE DATABASE {db_name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        print(f"✓ Created database: {db_name}")

    except MySQLError as e:
        print(f"Error creating database: {e}")
        sys.exit(1)

    finally:
        cursor.close()


def create_user(connection, db_name, username, password):
    """Create database user with appropriate permissions."""
    cursor = connection.cursor()

    try:
        # Drop user if exists
        cursor.execute(f"DROP USER IF EXISTS '{username}'@'localhost'")

        # Create user
        cursor.execute(f"CREATE USER '{username}'@'localhost' IDENTIFIED BY '{password}'")
        print(f"✓ Created user: {username}")

        # Grant permissions
        cursor.execute(f"""
            GRANT SELECT, INSERT, UPDATE, DELETE
            ON {db_name}.*
            TO '{username}'@'localhost'
        """)
        print(f"✓ Granted permissions to {username}")

        cursor.execute("FLUSH PRIVILEGES")

    except MySQLError as e:
        print(f"Error creating user: {e}")
        sys.exit(1)

    finally:
        cursor.close()


def execute_schema(connection, db_name, schema_file):
    """Execute the schema.sql file."""
    cursor = connection.cursor()

    try:
        # Switch to database
        cursor.execute(f"USE {db_name}")

        # Read schema file
        with open(schema_file, 'r') as f:
            schema_sql = f.read()

        # Split by semicolon and execute each statement
        statements = [s.strip() for s in schema_sql.split(';') if s.strip()]

        for statement in statements:
            if statement:
                cursor.execute(statement)

        connection.commit()
        print(f"✓ Executed schema from {schema_file}")

        # Count tables
        cursor.execute("SHOW TABLES")
        tables = cursor.fetchall()
        print(f"✓ Created {len(tables)} tables")

    except MySQLError as e:
        print(f"Error executing schema: {e}")
        sys.exit(1)

    finally:
        cursor.close()


def insert_sites(connection, sites_config):
    """Insert initial site configuration."""
    cursor = connection.cursor()

    try:
        for site in sites_config:
            cursor.execute("""
                INSERT INTO sites (domain, display_name, cloudflare_zone_id, gsc_property_url, bing_site_url)
                VALUES (%s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    display_name = VALUES(display_name),
                    cloudflare_zone_id = VALUES(cloudflare_zone_id),
                    gsc_property_url = VALUES(gsc_property_url),
                    bing_site_url = VALUES(bing_site_url)
            """, (
                site['domain'],
                site['display_name'],
                site.get('cloudflare_zone_id'),
                site.get('gsc_property_url'),
                site.get('bing_site_url')
            ))

        connection.commit()
        print(f"✓ Inserted {len(sites_config)} sites")

    except MySQLError as e:
        print(f"Error inserting sites: {e}")
        sys.exit(1)

    finally:
        cursor.close()


def output_env_variables(host, port, db_name, username, password):
    """Output environment variables to add to .env file."""
    print()
    print("=" * 80)
    print("Setup Complete!")
    print("=" * 80)
    print()
    print("Add the following to /opt/agents/.env:")
    print()
    print("# MySQL Database for Traffic Monitor")
    print(f"MYSQL_HOST={host}")
    print(f"MYSQL_PORT={port}")
    print(f"MYSQL_DATABASE={db_name}")
    print(f"MYSQL_USER={username}")
    print(f"MYSQL_PASSWORD={password}")
    print()
    print("You'll also need to add these (if not already present):")
    print()
    print("# Cloudflare API")
    print("CF_API_TOKEN=<your_cloudflare_api_token>")
    print("CF_ZONE_HOMEESSENTIALS=<zone_id_1>")
    print("CF_ZONE_DIGITALWELLNESS=<zone_id_2>")
    print("CF_ZONE_HONESTREVIEW=<zone_id_3>")
    print()
    print("# Google Search Console")
    print("GSC_SERVICE_ACCOUNT_JSON=/opt/agents/traffic-monitor/config/gsc-service-account.json")
    print()
    print("# Bing Webmaster Tools")
    print("BING_API_KEY=<your_bing_api_key>")
    print()
    print("=" * 80)


def main():
    """Main setup function."""
    # Get MySQL root credentials
    root_creds = get_root_credentials()

    # Database and user configuration
    db_name = "traffic_monitor"
    db_user = "traffic_monitor_user"
    db_password = generate_password(20)

    # Connect to MySQL
    print("\nConnecting to MySQL...")
    connection = connect_to_mysql(root_creds)
    print("✓ Connected to MySQL")

    # Create database
    print(f"\nCreating database: {db_name}")
    create_database(connection, db_name)

    # Create user
    print(f"\nCreating user: {db_user}")
    create_user(connection, db_name, db_user, db_password)

    # Execute schema
    print("\nExecuting schema...")
    schema_file = Path(__file__).parent / "schema.sql"
    execute_schema(connection, db_name, schema_file)

    # Insert initial sites
    print("\nInserting initial sites...")
    sites = [
        {
            'domain': 'homeessentialslab.com',
            'display_name': 'Home Essentials Lab',
            'cloudflare_zone_id': '${CF_ZONE_HOMEESSENTIALS}',
            'gsc_property_url': 'sc-domain:homeessentialslab.com',
            'bing_site_url': 'https://www.homeessentialslab.com'
        },
        {
            'domain': 'digitalwellnesslabs.com',
            'display_name': 'Digital Wellness Labs',
            'cloudflare_zone_id': '${CF_ZONE_DIGITALWELLNESS}',
            'gsc_property_url': 'sc-domain:digitalwellnesslabs.com',
            'bing_site_url': 'https://www.digitalwellnesslabs.com'
        },
        {
            'domain': 'honestreviewguides.com',
            'display_name': 'Honest Review Guides',
            'cloudflare_zone_id': '${CF_ZONE_HONESTREVIEW}',
            'gsc_property_url': 'sc-domain:honestreviewguides.com',
            'bing_site_url': 'https://www.honestreviewguides.com'
        }
    ]

    insert_sites(connection, sites)

    # Close connection
    connection.close()

    # Output environment variables
    output_env_variables(
        root_creds['host'],
        root_creds['port'],
        db_name,
        db_user,
        db_password
    )

    print("\nNext steps:")
    print("1. Add the environment variables to /opt/agents/.env")
    print("2. Add your API credentials to .env")
    print("3. Run: python cli.py validate-credentials")
    print("4. Run: python cli.py collect")
    print()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nSetup interrupted by user")
        sys.exit(130)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)
